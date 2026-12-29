"""Deleting, renaming, amending and cancelling a division.

Issue #208. The four commands that change a division after it exists. They divide cleanly in two,
and the division is the point of the file.

**Delete, rename and amend are for a season being set up, in Placements. Cancel is for a season
already running**, as is one amendment alone: a division's role deleted from the server is replaced
there, nobody holding it any longer (#1111). A season being set up has nothing armed — no jobs, no roles granted, no lineups
posted — so a division in it can simply go. Once the season is under way that is no longer true,
and `/division cancel` is the irreversible, confirmation-guarded alternative: it stands the
division down, cancels every scheduled job it owns and tells the drivers, rather than removing rows
that results and standings now point at. Each command's own refusal names itself, so a manager who
reached for the wrong one is told which one they are in — each pinned word for word by a case of
its own, because a reader collapsing them into one shared guard would lose exactly that.

**A name is a division's identity in every command that follows.** They all resolve a division
by name, since a slash command takes a name and not an id, so rename and amend both refuse a
name another division already holds — and both exclude the division being renamed from that
check, or renaming `Pro` to `PRO` would refuse itself.

**Delete, rename and amend are changes on the queue** (#283). Each asks the change queue for a
change of its own, whose one save writes the division, its audit entry (the division as it stood
and as it stands) and its line; a delete's save holds the modules' deletes, through the delete
hooks, with it. Amend changes only what it was given, so a manager amending a tier does not have
the role rewritten with a default. Every refusal is judged at the ask and again as the change
starts, the division judged by the id it had at the ask, so that a name or a tier taken meanwhile,
or a driver placed meanwhile, is refused in the ask's words rather than reaching the schema's
rule.

**Cancel asks first, in a private panel (#830).** It is irreversible and it stands down a
division's whole calendar, so the command offers "🗑️ Cancel the division" beside "Keep it", and
nothing is asked until the act's button is pressed.

**Cancel is carried out on the change queue (#439).** The command keeps only the gates it needs
to find the division — a season being raced and not archived, the division by name — and then
offers its panel; the act's button asks the queue for the change, whose acknowledgement is the
press's response. The gate after the lookup
(already cancelled) is the change type's check, made when the change is asked for and again when
it runs; it, and what the change does, are tested in `test_division_cancel_change.py`.
"""
from __future__ import annotations

import os
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from leaguebot.core.cogs.division_cog import DivisionCog
from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.core.services.seasons.season_service import SeasonImmutableError
from tests.support.division_roles import (
    HELD,
    LOST_MEANWHILE,
    MADE_THE_LEAGUE_ADMIN_ROLE,
    UNGRANTABLE,
    WANTED,
    as_logged,
    held_by_an_ended_season,
    refused_as,
    refused_as_the_role_of,
    role_server,
    write_each,
)
from tests.support.setup_rounds import (
    NAMED,
    NOW,
    acknowledged,
    refusal_line,
    repeated,
    setup_league,
)
from tests.support.undecorate import undecorate
from leaguebot.core.models.season import SeasonStage

SERVER_ID = 10008
SEASON_ID = 1
DIVISION_ID = 11
ACTOR_ID = 77


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


async def _make_db(tmp_path, *, status: str = "SETUP", name: str = "division_amend") -> str:
    db_path = os.path.join(str(tmp_path), f"{name}.db")
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO server_configs (server_id, manager_role_id, "
            "interaction_channel_id, log_channel_id) VALUES (?, 900, 100, 101)",
            (SERVER_ID,),
        )
        await db.execute(
            "INSERT INTO seasons (id, season_number, start_date, status) "
            "VALUES (?, 1, '2026-01-01', ?)",
            (SEASON_ID, status),
        )
        await db.execute(
            "INSERT INTO divisions (id, season_id, name, tier, mention_role_id) "
            "VALUES (?, ?, 'Pro', 1, 555)",
            (DIVISION_ID, SEASON_ID),
        )
        await db.commit()
    return db_path


def _division(name="Pro", tier=1, *, id=DIVISION_ID, status="ACTIVE"):
    return SimpleNamespace(
        id=id,
        name=name,
        tier=tier,
        status=status,
        mention_role_id=555,
    )


def _make_cog(
    db_path: str,
    *,
    divisions=None,
    season=SimpleNamespace(
        id=SEASON_ID, status="ACTIVE", stage=SeasonStage.ONGOING, season_number=4
    ),
    immutable: bool = False,
    rounds=None,
) -> DivisionCog:
    bot = MagicMock()
    bot.db_path = db_path
    bot.season_service = MagicMock()
    divisions = divisions if divisions is not None else [_division()]
    bot.season_service.get_divisions = AsyncMock(return_value=divisions)
    bot.season_service.get_confirmed_season = AsyncMock(return_value=season)
    bot.season_service.assert_season_mutable = AsyncMock(
        side_effect=SeasonImmutableError("archived") if immutable else None
    )
    bot.season_service.get_division_rounds = AsyncMock(
        return_value=rounds if rounds is not None else []
    )
    bot.season_service.cancel_division = AsyncMock(return_value=None)
    bot.season_service.wind_down_ongoing = AsyncMock(return_value=False)
    bot.scheduler_service = MagicMock()
    bot.round_jobs = MagicMock()
    bot.round_jobs.cancel_round = MagicMock(return_value=None)
    bot.change_queue = MagicMock()
    # The change's id, as the queue gives it once the change is asked for.
    bot.change_queue.ask = AsyncMock(return_value=1)
    bot.change_queue.refused_now = AsyncMock(return_value=False)
    bot.output_router = MagicMock()
    bot.output_router.post_log = AsyncMock(return_value=None)

    return DivisionCog(bot)


def _interaction(*, channel=None):
    interaction = MagicMock()
    interaction.guild_id = SERVER_ID
    interaction.guild = MagicMock()
    interaction.guild.get_channel = MagicMock(return_value=channel)
    interaction.user = MagicMock()
    interaction.user.id = ACTOR_ID
    interaction.user.display_name = "Manager"
    interaction.user.__str__ = lambda self: "Manager#0001"  # type: ignore[assignment]
    interaction.response = MagicMock()
    interaction.response.send_message = AsyncMock()
    interaction.response.defer = AsyncMock()
    interaction.followup = MagicMock()
    interaction.followup.send = AsyncMock()
    return interaction


def _run_by_the_manager(cog, command: str):
    """The manager's interaction for *command*, connected to the cog's log channel."""
    interaction = _interaction()
    interaction.client = cog.bot
    interaction.command.qualified_name = command
    return interaction


def _logged(cog) -> list[str]:
    return [str(call.args[0]) for call in cog.bot.output_router.post_log.await_args_list]


def _replied(interaction) -> str:
    return "\n".join(
        str(call.args[0])
        for call in interaction.response.send_message.await_args_list
        + interaction.followup.send.await_args_list
        if call.args
    )


def _role(role_id: int = 999, name: str = "Am drivers"):
    role = MagicMock(spec=discord.Role)
    role.id = role_id
    role.name = name
    role.mention = f"<@&{role_id}>"
    return role


async def _cancel(cog, interaction, *, name="Pro"):
    """Run the command. What the change does once asked is the change queue's, and is tested in
    `test_division_cancel_change.py`; here the command is held to offering its panel and, once the
    act's button is pressed, asking the change, once, for the right division."""
    await undecorate(DivisionCog.division_cancel)(cog, interaction, name)


def _offered(interaction) -> tuple[str, object]:
    """The text and the view of the one private panel the command offered."""
    interaction.response.send_message.assert_awaited_once()
    call = interaction.response.send_message.await_args
    assert call.kwargs.get("ephemeral") is True
    content = call.args[0] if call.args else call.kwargs["content"]
    return str(content), call.kwargs["view"]


def _pressed_by_the_manager(cog):
    """The manager's press of a button on the panel, not yet answered: answered by editing the
    panel, as a panel closes in place."""
    press = _as_discord(_run_by_the_manager(cog, "division cancel"))
    press.response.edit_message = AsyncMock(side_effect=press.response.defer.side_effect)
    return press


async def _settle() -> None:
    """Let the work the panel started in the background (its open and end notes) run out."""
    import asyncio

    from leaguebot.framework.utils import background

    for _ in range(5):
        await asyncio.sleep(0)
        if background._running:
            await asyncio.gather(*list(background._running))


async def _cancel_pressed(cog, interaction, *, name="Pro"):
    """Run the command and press the act's button on the panel it offered, as the manager."""
    await _cancel(cog, interaction, name=name)
    await _settle()
    _text, view = _offered(interaction)
    press = _pressed_by_the_manager(cog)
    await view.confirm.callback(press)
    await _settle()
    return press


def _changes_asked(cog) -> list:
    """The changes asked of the queue, the panel's own open and end notes left out."""
    calls = cog.bot.change_queue.ask.await_args_list
    return [call for call in calls
            if not str(call.args[0] if call.args else call.kwargs["kind"]).startswith(
                "confirmation.")]


def _asked(cog) -> tuple[str, dict]:
    """The kind and the payload of the one change asked of the queue."""
    asked = _changes_asked(cog)
    assert len(asked) == 1, asked
    call = asked[0]
    kind = call.args[0] if call.args else call.kwargs["kind"]
    payload = call.args[1] if len(call.args) > 1 else call.kwargs["payload"]
    return kind, payload


# ---------------------------------------------------------------------------
# /division rename and /division amend, on the change queue (#283)
# ---------------------------------------------------------------------------
#
# Each command asks the change queue for a change of its own on the league's lane, and the queue's
# acknowledgement is its reply. One save writes the division's new name, or for amend its name,
# tier and role, the audit entry recording the division as it stood and as it stands, and the log
# channel's line, stamped with the queue's clock. Every refusal is judged at the ask and again as
# the change starts, in the same words; the division is the one named at the ask, judged by its id
# from then on. These run on the league `setup_league` gives, its season being set up holding Pro
# (tier 1, role 555) and Am (tier 2, role 556), as the database alone holds them after a restart.

#: Pro and Am, as `setup_league` takes them: no rounds.
_HELD = (("Pro", 1, 555, ()), ("Am", 2, 556, ()))

#: Pro and Am as `_divisions` reads them, before anything is changed.
_STANDING = [("Pro", 1, 555), ("Am", 2, 556)]
#: Each command as the log channel names it in a refusal.
_RENAME = "`/division rename`"
_AMEND = "`/division amend`"
_DELETE = "`/division delete`"

#: `/division amend` refused where the season is neither in Placements nor being raced.
_AMEND_NOT_NOW = (
    "❌ `/division amend` is only permitted while the season is in placements or, to replace a role "
    "no longer on the server, while it is being raced."
)
#: The same, once the season is raced, where a name or a tier is given.
_ROLE_ALONE = f"{_AMEND_NOT_NOW} Give `role` alone."
_STAGE_NOT_WIDENED = "#1111: `/division amend` still names Placements alone"


async def _league(tmp_path, *, stage: str | None = "PLACEMENTS", raced: bool = False):
    """`setup_league`'s league, season #1 being set up in *stage* and holding Pro and Am; with
    *raced*, that season approved and under way instead, so that none is being set up."""
    league = await setup_league(tmp_path, stage=stage, divisions=_HELD)
    if raced:
        async with get_connection(league.db_path) as db:
            await db.execute("UPDATE seasons SET status = 'ACTIVE', stage = 'ONGOING'")
            await db.execute("UPDATE divisions SET status = 'ACTIVE'")
            await db.commit()
    return league


async def _ask_rename(league, current: str = "Pro", new: str = "Elite"):
    """`/division rename` of *current* to *new*, as the league manager Admin (4242) runs it: the
    interaction."""
    from tests.support.settings_league import interaction

    asked = interaction(league.bot, "division rename")
    await undecorate(DivisionCog.division_rename)(DivisionCog(league.bot), asked, current, new)
    return asked


async def _ask_amend(league, name: str = "Pro", *, new_name=None, tier=None, role=None):
    """`/division amend` of *name*, as the league manager Admin (4242) runs it: the
    interaction."""
    from tests.support.settings_league import interaction

    asked = interaction(league.bot, "division amend")
    await undecorate(DivisionCog.division_amend)(
        DivisionCog(league.bot), asked, name, new_name, tier, role
    )
    return asked


async def _ask_delete(league, name: str = "Pro"):
    """`/division delete` of *name*, as Admin (4242) runs it: the interaction."""
    from tests.support.settings_league import interaction

    asked = interaction(league.bot, "division delete")
    await undecorate(DivisionCog.division_delete)(DivisionCog(league.bot), asked, name)
    return asked


def _renaming(old: str, new: str) -> str:
    """How the queue words `/division rename` of *old* to *new*."""
    return f"Renaming division **{old}** to **{new}**"


def _amending(name: str) -> str:
    """How the queue words `/division amend` of *name*."""
    return f"Amending division **{name}**"


def _listed(rows: list[tuple[str, int, int]]) -> str:
    """The season's divisions as a reply lists them, *rows* as `_divisions` reads them."""
    return "**Divisions:**\n" + "\n".join(f"  📂 **{n}** (Tier {t}) | <@&{r}>" for n, t, r in rows)


def _renamed(old: str, new: str, rows: list[tuple[str, int, int]]) -> str:
    """`/division rename`'s reply once saved, word for word."""
    return f"✅ Division **{old}** renamed to **{new}**.\n\n" + _listed(rows)


def _amended(name: str, rows: list[tuple[str, int, int]]) -> str:
    """`/division amend`'s reply once saved, word for word: *name* is the name it had."""
    return f"✅ Division **{name}** amended.\n\n" + _listed(rows)


def _rename_line(old: str, new: str) -> str:
    """`/division rename`'s line in the log channel, word for word: the name it now bears, with
    the name it replaced (#803)."""
    return f"{NAMED} | /division rename | Success\n  name: {new} (was {old})"


def _amend_line(name: str, *given: str) -> str:
    """`/division amend`'s line in the log channel, word for word: *given* is each field asked
    for, as the line states it, with the value it replaced (#803)."""
    return f"{NAMED} | /division amend | Success\n  division: {name}" + "".join(
        f"\n  {field}" for field in given
    )


def _discarded(command: str, name: str) -> str:
    """The reply once a league admin has discarded the stopped save of `/division <command>` of
    *name*: nothing was done. The delete's words are this slice's own (#283), in the pattern of
    rename's and amend's."""
    done = {"rename": "renamed", "amend": "amended", "delete": "deleted"}[command]
    return (
        f"Nothing was {done}: division **{name}** stands as it was. "
        f"Run `/division {command}` again."
    )


async def _divisions(db_path: str) -> list[tuple[str, int, int]]:
    """Every division, as (name, tier, role id), by tier."""
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT name, tier, mention_role_id FROM divisions ORDER BY tier, name"
        )
        return [tuple(row) for row in await cursor.fetchall()]


async def _division_id(db_path: str, name: str) -> int:
    async with get_connection(db_path) as db:
        cursor = await db.execute("SELECT id FROM divisions WHERE name = ?", (name,))
        return (await cursor.fetchone())[0]


async def _writes_of_the_change_queued(db_path: str) -> tuple[str, ...]:
    """The tables the one change queued declares its save may write, as the builder registers
    its kind."""
    from leaguebot.__main__ import register_change_types
    from tests.support.change_queue import change_rows

    [queued] = await change_rows(db_path)
    builder = MagicMock()
    register_change_types(builder)
    [change_type] = [
        call.args[0] for call in builder.change_queue.register.call_args_list
        if call.args[0].kind == queued["kind"]
    ]
    return change_type.writes


async def test_a_division_rename_its_audit_entry_and_line_are_one_save(tmp_path):
    """The core specification's record of what changed. Season #1 is being set up, in Placements,
    holding Pro (tier 1, role 555) and Am (tier 2, role 556). The league manager Admin (4242) runs
    `/division rename` of Pro to Elite. They are answered at once with the queue's
    acknowledgement, "Renaming division **Pro** to **Elite**", naming its first job, and nothing
    is saved until the queue runs the change, whose kind declares its save may write the divisions
    alone. Once it has, the season holds Elite (tier 1, role 555) and Am; one audit entry,
    `DIVISION_RENAMED`, by Admin, on the division, stamped with the queue's clock, records it as it
    stood (Pro, tier 1, role 555) and as it stands (Elite, tier 1, role 555); the log channel holds
    the success line alone, giving the name it bears, with the name it replaced,
    "name: Elite (was Pro)" (#803); and the acknowledgement is updated to today's
    reply, word for word, the divisions listed by tier."""
    from tests.support.change_queue import run_queue, step_rows
    from tests.support.settings_league import audit_rows, last_said, log_lines, said

    league = await _league(tmp_path)
    pro = await _division_id(league.db_path, "Pro")
    asked = await _ask_rename(league)

    first_job = (await step_rows(league.db_path))[0]["id"]
    assert said(asked)[0] == (
        f"{acknowledged(_renaming('Pro', 'Elite'))} It begins with job #{first_job}."
    )
    assert await _writes_of_the_change_queued(league.db_path) == ("divisions",)
    assert await _divisions(league.db_path) == _STANDING
    await run_queue(league.bot)

    after = [("Elite", 1, 555), ("Am", 2, 556)]
    assert await _divisions(league.db_path) == after
    [entry] = await audit_rows(league.db_path)
    assert (entry["change_type"], entry["actor_id"], entry["division_id"]) == (
        "DIVISION_RENAMED", 4242, pro
    )
    assert entry["old_value"] == {"name": "Pro", "tier": 1, "mention_role_id": 555}
    assert entry["new_value"] == {"name": "Elite", "tier": 1, "mention_role_id": 555}
    assert entry["timestamp"] == NOW.isoformat()
    assert await log_lines(league) == [_rename_line("Pro", "Elite")]
    assert last_said(asked) == _renamed("Pro", "Elite", after)


async def test_a_division_amendment_its_audit_entry_and_line_are_one_save(tmp_path):
    """The core specification's record of what changed. Season #1 is being set up, in Placements,
    holding Pro (tier 1, role 555) and Am (tier 2, role 556). The league manager Admin (4242) runs
    `/division amend` of Pro to tier 3, giving nothing else. They are answered at once with the
    queue's acknowledgement, "Amending division **Pro**", naming its first job, and nothing is
    saved until the queue runs the change, whose kind declares its save may write the divisions
    alone. Once it has, Pro stands at tier 3 with its name and role as they were, and Am is
    untouched; one audit entry, `DIVISION_AMENDED`, by Admin, on Pro, stamped with the queue's
    clock, records the division whole as it stood (Pro, tier 1, role 555) and as it stands (Pro,
    tier 3, role 555), the fields not amended included, so that it reads as the division's state
    either side rather than as a difference; the log channel holds the success line alone,
    naming the tier and nothing else, with the tier it replaced, "tier: 3 (was 1)" (#803); and
    the acknowledgement is updated to today's reply, word for word, the divisions listed by
    tier."""
    from tests.support.change_queue import run_queue, step_rows
    from tests.support.settings_league import audit_rows, last_said, log_lines, said

    league = await _league(tmp_path)
    pro = await _division_id(league.db_path, "Pro")
    asked = await _ask_amend(league, tier=3)

    first_job = (await step_rows(league.db_path))[0]["id"]
    assert said(asked)[0] == f"{acknowledged(_amending('Pro'))} It begins with job #{first_job}."
    assert await _writes_of_the_change_queued(league.db_path) == ("divisions",)
    assert await _divisions(league.db_path) == _STANDING
    await run_queue(league.bot)

    after = [("Am", 2, 556), ("Pro", 3, 555)]
    assert await _divisions(league.db_path) == after
    [entry] = await audit_rows(league.db_path)
    assert (entry["change_type"], entry["actor_id"], entry["division_id"]) == (
        "DIVISION_AMENDED", 4242, pro
    )
    assert entry["old_value"] == {"name": "Pro", "tier": 1, "mention_role_id": 555}
    assert entry["new_value"] == {"name": "Pro", "tier": 3, "mention_role_id": 555}
    assert entry["timestamp"] == NOW.isoformat()
    assert await log_lines(league) == [_amend_line("Pro", "tier: 3 (was 1)")]
    assert last_said(asked) == _amended("Pro", after)


@pytest.mark.parametrize(
    "asked, after, given",
    [
        pytest.param(
            {"new_name": "Elite"}, [("Elite", 1, 555), ("Am", 2, 556)],
            ("name: Elite (was Pro)",),
            id="a-new-name",
        ),
        pytest.param(
            {"role": (888, "Elite drivers")}, [("Pro", 1, 888), ("Am", 2, 556)],
            ("role: Elite drivers (was `<@&555>`)",),
            id="a-new-role-logged-by-name",
        ),
        pytest.param(
            {"new_name": "Elite", "tier": 3, "role": (888, "Elite drivers")},
            [("Am", 2, 556), ("Elite", 3, 888)],
            ("name: Elite (was Pro)", "tier: 3 (was 1)", "role: Elite drivers (was `<@&555>`)"),
            id="all-three-at-once",
        ),
    ],
)
async def test_each_field_of_a_division_is_amended_as_asked(tmp_path, asked, after, given):
    """Season #1 is being set up, in Placements, holding Pro (tier 1, role 555) and Am (tier 2,
    role 556). The manager runs `/division amend` of Pro, giving only a new name, Elite; only a new
    role, 888, named Elite drivers; or all three at once, Elite at tier 3 with role 888. The queue
    runs it. Pro holds what was given and every field not given as it was, so that no field slips
    into the save with a default; Am is untouched; one audit entry is written; the success line
    names each field given and no other, the role by its name rather than its id, each with the
    value it replaced, the role it replaced by its mention as the log channel writes it,
    "`<@&555>`" (#803); and the reply is today's, word for word, naming the division by the name
    it had."""
    from tests.support.change_queue import run_queue
    from tests.support.settings_league import audit_rows, last_said, log_lines

    league = await _league(tmp_path)
    if "role" in asked:
        asked = {**asked, "role": _role(*asked["role"])}
    replied = await _ask_amend(league, **asked)
    await run_queue(league.bot)

    assert await _divisions(league.db_path) == after
    assert len(await audit_rows(league.db_path)) == 1
    assert await log_lines(league) == [_amend_line("Pro", *given)]
    assert last_said(replied) == _amended("Pro", after)


@pytest.mark.parametrize("command", ["rename", "amend"])
async def test_a_failed_division_rename_or_amendment_changes_nothing(tmp_path, command):
    """Season #1 is being set up, in Placements, holding Pro and Am. The manager runs `/division
    rename` of Pro to Elite, or `/division amend` of Pro to tier 3, and as the queue runs it the
    database fails writing the audit entry. Nothing of the change is saved, the division and its
    audit entry being one save: Pro and Am stand as they were, no audit entry is written, and the
    log channel holds no success line. The league's lane stops at the job, as any failed job stops
    it. Once a league admin discards the stopped job, the manager's reply says that nothing was
    renamed, or amended, that Pro stands as it was, and to run the command again; and the lane is
    clear."""
    from tests.support.change_queue import discard_job, run_queue, stopped_job
    from tests.support.settings_league import audit_rows, fault_in, last_said, log_lines

    league = await _league(tmp_path)
    if command == "rename":
        asked = await _ask_rename(league)
    else:
        asked = await _ask_amend(league, tier=3)
    with fault_in("leaguebot.framework.services.queue.change_queue.record_change_on"):
        await run_queue(league.bot)

    assert await _divisions(league.db_path) == _STANDING
    assert await audit_rows(league.db_path) == []
    assert not any("| Success" in line for line in await log_lines(league))
    assert await stopped_job(league.db_path) is not None

    await discard_job(league.bot)

    assert last_said(asked) == _discarded(command, "Pro")
    assert await stopped_job(league.db_path) is None


async def _rename_am_to_elite(league):
    return await _ask_rename(league, "Am", "Elite")


async def _amend_am_to_elite(league):
    return await _ask_amend(league, "Am", new_name="Elite")


async def _amend_am_to_tier_3(league):
    return await _ask_amend(league, "Am", tier=3)


async def _delete_pro(db) -> None:
    await db.execute("DELETE FROM divisions WHERE name = 'Pro'")


async def _replace_pro(db) -> None:
    await db.execute("DELETE FROM divisions WHERE name = 'Pro'")
    await db.execute(
        "INSERT INTO divisions (season_id, name, mention_role_id, tier) "
        "VALUES ((SELECT id FROM seasons), 'Pro', 557, 3)"
    )


async def _approve_the_season(db) -> None:
    await db.execute("UPDATE seasons SET status = 'ACTIVE', stage = 'ONGOING'")
    await db.execute("UPDATE divisions SET status = 'ACTIVE'")


@pytest.mark.parametrize(
    "command, asked, first, meanwhile, reply, after, successes",
    [
        pytest.param(
            "rename", {"new": "elite"}, _rename_am_to_elite, None,
            "❌ A division named **elite** already exists.",
            [("Pro", 1, 555), ("Elite", 2, 556)], [_rename_line("Am", "Elite")],
            id="rename-a-second-rename-onto-the-same-name",
        ),
        pytest.param(
            "rename", {}, None, _delete_pro,
            "❌ Division `Pro` not found.",
            [("Am", 2, 556)], [],
            id="rename-the-division-deleted",
        ),
        pytest.param(
            "rename", {}, None, _replace_pro,
            "❌ Division `Pro` not found.",
            [("Am", 2, 556), ("Pro", 3, 557)], [],
            id="rename-the-division-deleted-and-another-given-its-name",
        ),
        pytest.param(
            "rename", {}, None, _approve_the_season,
            "❌ `/division rename` can only be used while the season is in placements.",
            _STANDING, [],
            id="rename-the-season-approved",
        ),
        pytest.param(
            "amend", {"new_name": "elite"}, _amend_am_to_elite, None,
            "❌ A division named **elite** already exists.",
            [("Pro", 1, 555), ("Elite", 2, 556)], [_amend_line("Am", "name: Elite (was Am)")],
            id="amend-a-second-amendment-onto-the-same-name",
        ),
        pytest.param(
            "amend", {"tier": 3}, _amend_am_to_tier_3, None,
            "⛔ A division with tier **3** already exists in this season.",
            [("Pro", 1, 555), ("Am", 3, 556)], [_amend_line("Am", "tier: 3 (was 2)")],
            id="amend-a-second-amendment-onto-the-same-tier",
        ),
        pytest.param(
            "amend", {"tier": 3}, None, _delete_pro,
            "❌ Division `Pro` not found.",
            [("Am", 2, 556)], [],
            id="amend-the-division-deleted",
        ),
        pytest.param(
            "amend", {"tier": 4}, None, _replace_pro,
            "❌ Division `Pro` not found.",
            [("Am", 2, 556), ("Pro", 3, 557)], [],
            id="amend-the-division-deleted-and-another-given-its-name",
        ),
        pytest.param(
            "amend", {"tier": 3}, None, _approve_the_season, _ROLE_ALONE,
            _STANDING, [],
            id="amend-the-season-approved",
            marks=pytest.mark.xfail(strict=True, reason=_STAGE_NOT_WIDENED),
        ),
    ],
)
async def test_a_division_rename_or_amendment_is_judged_again_as_it_starts(
    tmp_path, command, asked, first, meanwhile, reply, after, successes
):
    """Season #1 is being set up, in Placements, holding Pro (tier 1, role 555) and Am (tier 2,
    role 556). The manager runs `/division rename` of Pro to Elite, or `/division amend` of Pro,
    and nothing is saved at the ask. Either it is asked second, after a change it races to the same
    end: Am renamed, or amended, to Elite while Pro is to elite, or Am amended to tier 3 while Pro
    is too, each acknowledged; or, before the queue runs it, Pro is deleted, Pro is deleted and
    another division named Pro is added at tier 3 with role 557, or the season is approved and
    under way. The queue runs. The first change, where there is one, goes through; Pro's is refused
    as it starts, in the words it would meet at the ask, its acknowledgement updated to them: a
    name or a tier taken meanwhile is refused by the check rather than reaching the schema's rule
    and the failure reply, and the division judged is the one named at the ask, so that a division
    given its name since is never changed in its place. The log channel records the first's success
    line, where there is one, and the refusal; one audit entry is written for each change that
    went through; and the queue is not stopped."""
    from tests.support.change_queue import run_queue, stopped_job
    from tests.support.settings_league import audit_rows, last_said, log_lines

    league = await _league(tmp_path)
    if first is not None:
        await first(league)
    if command == "rename":
        refused = await _ask_rename(league, **{"current": "Pro", "new": "Elite", **asked})
    else:
        refused = await _ask_amend(league, "Pro", **asked)
    if meanwhile is not None:
        async with get_connection(league.db_path) as db:
            await meanwhile(db)
            await db.commit()
    await run_queue(league.bot)

    assert last_said(refused) == reply
    assert await _divisions(league.db_path) == after
    assert len(await audit_rows(league.db_path)) == len(successes)
    what = _RENAME if command == "rename" else _AMEND
    assert await log_lines(league) == [*successes, refusal_line(what, reply)]
    assert await stopped_job(league.db_path) is None


@pytest.mark.parametrize(
    "command",
    [
        pytest.param("rename"),
        pytest.param("amend"),
    ],
)
async def test_a_division_rename_or_amendment_asked_again_while_it_waits_is_refused_as_a_repeat(
    tmp_path, command
):
    """The core specification's "How a change is carried out": a request repeating a change that
    has not started, with nothing else asked for since on its lane, is refused, saying so. Season #1
    is being set up, in Placements, holding Pro and Am. The manager runs `/division rename` of Pro
    to Elite, or `/division amend` of Pro to tier 3, and is acknowledged; before the queue runs it,
    they run the same command again. The second is refused at once, in the queue's words, as a
    change already asked for and not yet started, and the log channel takes that refusal as a line;
    only the one change is queued. The queue runs it: Pro is changed once, with its one audit
    entry, and the log channel holds the refusal and then the success line."""
    from tests.support.change_queue import change_rows, run_queue
    from tests.support.settings_league import audit_rows, log_lines, said

    league = await _league(tmp_path)
    if command == "rename":
        ask, doing, what = _ask_rename, _renaming("Pro", "Elite"), _RENAME
        after, line = [("Elite", 1, 555), ("Am", 2, 556)], _rename_line("Pro", "Elite")
        first, repeat = await ask(league), await ask(league)
    else:
        doing, what = _amending("Pro"), _AMEND
        after, line = [("Am", 2, 556), ("Pro", 3, 555)], _amend_line("Pro", "tier: 3 (was 1)")
        first, repeat = await _ask_amend(league, tier=3), await _ask_amend(league, tier=3)

    assert said(first)[0].startswith(acknowledged(doing))
    assert said(repeat) == [repeated(doing)]
    assert len(await change_rows(league.db_path)) == 1
    await run_queue(league.bot)

    assert await _divisions(league.db_path) == after
    assert len(await audit_rows(league.db_path)) == 1
    assert await log_lines(league) == [refusal_line(what, repeated(doing)), line]


@pytest.mark.parametrize(
    "command, asked, after",
    [
        pytest.param(
            "rename", {"new": "PRO"}, [("PRO", 1, 555), ("Am", 2, 556)], id="rename",
        ),
        pytest.param(
            "amend", {"new_name": "PRO"}, [("PRO", 1, 555), ("Am", 2, 556)], id="amend",
        ),
    ],
)
async def test_a_division_may_be_given_a_variant_of_its_own_name(tmp_path, command, asked, after):
    """The name taken is judged among the other divisions alone, or correcting Pro to PRO would
    refuse itself; and a change of case is a change, the name being shown as it is written.
    Season #1 is being set up, in Placements, holding Pro and Am. The manager runs `/division
    rename` of Pro to PRO, or `/division amend` of Pro with the new name PRO, and the queue runs
    it. The division is named PRO, and the reply is today's, word for word."""
    from tests.support.change_queue import run_queue
    from tests.support.settings_league import last_said

    league = await _league(tmp_path)
    if command == "rename":
        replied = await _ask_rename(league, **asked)
    else:
        replied = await _ask_amend(league, **asked)
    await run_queue(league.bot)

    assert await _divisions(league.db_path) == after
    expected = _renamed("Pro", "PRO", after) if command == "rename" else _amended("Pro", after)
    assert last_said(replied) == expected


_A_MEMBER = "<@123456789012345678>"

_A_MENTION_REFUSED = (
    "❌ A mention of a member in the division name would notify them wherever it is "
    "posted. Remove it, then try again."
)


async def _rename_asked(league, asked):
    return await _ask_rename(league, **{"current": "Pro", "new": "Elite", **asked})


async def _amend_asked(league, asked):
    return await _ask_amend(league, **{"name": "Pro", "tier": 3, **asked})


@pytest.mark.parametrize(
    "command, arranged, asked, reply",
    [
        pytest.param(
            "rename", {"raced": True}, {},
            "❌ `/division rename` can only be used while the season is in placements.",
            id="rename-a_season_being_raced_and_none_being_set_up",
        ),
        *(
            pytest.param(
                "rename", {"stage": stage}, {},
                "❌ `/division rename` can only be used while the season is in placements.",
                id=f"rename-before_placements_{stage.lower()}",
            )
            for stage in ("CONFIGURATION", "WAITING", "SIGNUPS")
        ),
        pytest.param(
            "rename", {}, {"current": "Rookie"}, "❌ Division `Rookie` not found.",
            id="rename-an_unknown_division",
        ),
        pytest.param(
            "rename", {}, {"new": _A_MEMBER}, _A_MENTION_REFUSED,
            id="rename-a_member_mention_in_the_name",
        ),
        pytest.param(
            "rename", {}, {"new": "<@&987654321098765432> Elite"},
            "❌ A role mention in the division name would notify everybody it covers. Remove it, "
            "then try again.",
            id="rename-a_role_mention_in_the_name",
        ),
        pytest.param(
            "rename", {}, {"new": "am"}, "❌ A division named **am** already exists.",
            id="rename-a_name_already_taken",
        ),
        pytest.param(
            "amend", {}, {"tier": None},
            "❌ Provide at least one of: `new_name`, `tier`, `role`.",
            id="amend-no_option",
        ),
        pytest.param(
            "amend", {"raced": True}, {}, _ROLE_ALONE,
            id="amend-a_season_being_raced_and_none_being_set_up",
            marks=pytest.mark.xfail(strict=True, reason=_STAGE_NOT_WIDENED),
        ),
        *(
            pytest.param(
                "amend", {"stage": stage}, {}, _AMEND_NOT_NOW,
                id=f"amend-before_placements_{stage.lower()}",
                marks=pytest.mark.xfail(strict=True, reason=_STAGE_NOT_WIDENED),
            )
            for stage in ("CONFIGURATION", "WAITING", "SIGNUPS")
        ),
        pytest.param(
            "amend", {}, {"name": "Rookie"}, "❌ Division `Rookie` not found.",
            id="amend-an_unknown_division",
        ),
        pytest.param(
            "amend", {}, {"new_name": _A_MEMBER}, _A_MENTION_REFUSED,
            id="amend-a_member_mention_in_the_name",
        ),
        pytest.param(
            "amend", {}, {"new_name": "@everyone Elite"},
            "❌ `@everyone` in the division name would notify everybody it covers. Remove it, "
            "then try again.",
            id="amend-everyone_in_the_name",
        ),
        pytest.param(
            "amend", {}, {"new_name": "AM"}, "❌ A division named **AM** already exists.",
            id="amend-a_name_already_taken",
        ),
    ],
)
async def test_every_division_rename_and_amend_refusal_is_recorded(
    tmp_path, command, arranged, asked, reply
):
    """The core specification's record of what changed: a refusal is one line naming the member,
    what was refused and why. Season #1 is being set up, in Placements, holding Pro (tier 1, role
    555) and Am (tier 2, role 556), unless the case says otherwise. The league manager Admin (4242)
    runs `/division rename` of Pro to Elite, or `/division amend` of Pro to tier 3, with one thing
    wrong: the season approved and under way, so that none is being set up; the season still in
    configuration, waiting or signups; division Rookie, which does not exist; a new name holding a
    member's mention, a role's mention or `@everyone`; a new name another division holds in
    another case, am or AM; or, for amend, nothing given at all, which would leave the save nothing
    to write. The manager gets today's reply word for word and nothing else, nothing is asked of
    the change queue, Pro and Am stand as they were, no audit entry is written, and the log channel
    gets exactly one line, "⛔ `/division …` refused for `Admin` (`<@4242>`) — " and the reply's
    words."""
    from tests.support.change_queue import change_rows
    from tests.support.settings_league import audit_rows, log_lines, said

    league = await _league(tmp_path, **arranged)
    if command == "rename":
        replied = await _rename_asked(league, asked)
    else:
        replied = await _amend_asked(league, asked)

    assert said(replied) == [reply]
    assert await change_rows(league.db_path) == []
    assert await _divisions(league.db_path) == _STANDING
    assert await audit_rows(league.db_path) == []
    what = _RENAME if command == "rename" else _AMEND
    assert await log_lines(league) == [refusal_line(what, reply)]


@pytest.mark.parametrize(
    "tier,reply",
    [
        pytest.param(0, "⛔ Tier must be 1 or higher.", id="zero"),
        pytest.param(-1, "⛔ Tier must be 1 or higher.", id="negative"),
        pytest.param(
            2,
            "⛔ A division with tier **2** already exists in this season.",
            id="another_divisions_tier",
        ),
    ],
)
async def test_amending_to_a_tier_the_rule_refuses_is_refused_in_adds_words(tmp_path, tier, reply):
    """The core specification's Divisions: a tier is unique within its season and no lower than
    1. Season #1 is being set up, in Placements, holding Pro at tier 1 and Am at tier 2; the
    league manager Admin (4242) amends Pro's tier to 0, -1 or 2. The refusal is `/division add`'s,
    word for word, and nothing else is said; nothing is asked of the change queue; Pro keeps its
    tier and nothing is audited; and the log channel gets exactly one line, "⛔ `/division amend`
    refused for `Admin` (`<@4242>`) — " and the reply's words."""
    from tests.support.change_queue import change_rows
    from tests.support.settings_league import audit_rows, log_lines, said

    league = await _league(tmp_path)
    replied = await _ask_amend(league, tier=tier)

    assert said(replied) == [reply]
    assert await change_rows(league.db_path) == []
    assert await _divisions(league.db_path) == _STANDING
    assert await audit_rows(league.db_path) == []
    assert await log_lines(league) == [refusal_line(_AMEND, reply)]


# ---------------------------------------------------------------------------
# The role a division is amended to (#1111)
# ---------------------------------------------------------------------------
#
# In Placements the new role is judged as a new division's is (`test_division_add_duplicate.py`):
# what the bot can grant at the ask and not again, what holds the role at the ask, again as the
# change starts, and in its save [COR-DIV-026]. A division given the role it already holds is
# answered that nothing changed, and never refused for holding it, which
# `test_amending_a_division_to_the_values_that_stand_changes_nothing` pins.

_ROLE_NOT_JUDGED = "#1111: a division's new role is not judged"


async def _ask_wanted(league, role_id: int = WANTED, **fields):
    """`/division amend` of Pro giving it the role *role_id*, named Pro drivers, and *fields*: the
    interaction."""
    return await _ask_amend(league, role=_role(role_id, "Pro drivers"), **fields)


def _amend_refused(reply: str) -> str:
    """The log channel's line for `/division amend` refused with *reply*, its mentions in code."""
    return as_logged(refusal_line(_AMEND, reply))


@pytest.mark.parametrize("when", ["ask", "start"])
@pytest.mark.parametrize("holds, reply", HELD)
@pytest.mark.xfail(strict=True, reason=_ROLE_NOT_JUDGED)
async def test_a_division_amendment_is_refused_a_role_something_else_has(
    tmp_path, when, holds, reply
):
    """[COR-DIV-026], [COR-ROL-031], [COR-ROL-032]: the bot gives a division's role to each driver
    it places there, so the league admin role given a division would make a league admin of each of
    them. The season is in Placements, holding Pro (role 555) and Am. The manager runs `/division
    amend` of Pro with a role that is the league admin role, the manager role, both, the base role,
    the driver role, a team's, the Reserve team's or that of another division, Rookie: before they
    ask (*ask*), or once they are acknowledged and before the queue runs the change (*start*). They
    are refused, told what has the role; Pro keeps 555, no audit entry is written, the log channel
    takes the refusal as its one line, and the queue is not stopped."""
    from tests.support.change_queue import change_rows, run_queue, stopped_job
    from tests.support.settings_league import audit_rows, last_said, log_lines

    league = await _league(tmp_path)
    if when == "ask":
        await write_each(league.db_path, holds)
    asked = await _ask_wanted(league)
    assert len(await change_rows(league.db_path)) == (0 if when == "ask" else 1)
    if when == "start":
        await write_each(league.db_path, holds)
    await run_queue(league.bot)

    assert last_said(asked) == reply
    assert (await _divisions(league.db_path))[:2] == _STANDING
    assert await audit_rows(league.db_path) == []
    assert await log_lines(league) == [_amend_refused(reply)]
    assert await stopped_job(league.db_path) is None


async def test_a_division_may_be_given_the_role_a_division_of_an_ended_season_had(tmp_path):
    """[COR-DIV-026], [COR-ROL-032]: a division's role is kept from the other divisions of its own
    season alone, so a league may use last season's roles again. The season is in Placements,
    holding Pro (role 555) and Am, and the season before it, completed, had Rookie. The manager runs
    `/division amend` of Pro with Rookie's role. They are not refused: the queue runs the change,
    and Pro has the role."""
    from tests.support.change_queue import run_queue

    league = await _league(tmp_path)
    await write_each(league.db_path, held_by_an_ended_season())
    await _ask_wanted(league)
    await run_queue(league.bot)

    assert await _divisions(league.db_path) == [
        ("Pro", 1, WANTED), ("Am", 2, 556), ("Rookie", 9, WANTED),
    ]


@pytest.mark.parametrize("server, reply", UNGRANTABLE)
@pytest.mark.xfail(strict=True, reason=_ROLE_NOT_JUDGED)
async def test_a_division_amendment_is_refused_a_role_the_bot_cannot_grant(
    tmp_path, server, reply
):
    """[COR-DIV-026], [COR-ROL-009]: a role the bot cannot grant would stop the queue at every
    driver placed in the division. The season is in Placements, holding Pro (role 555) and Am. The
    manager runs `/division amend` of Pro with `@everyone`, a role an integration manages, one above
    the bot's highest, any role while the bot lacks Manage Roles, or one no longer on the server.
    They are refused at once, told why and what to do; nothing is asked of the queue, Pro keeps 555,
    no audit entry is written, and the log channel takes the refusal as its one line."""
    from tests.support.change_queue import change_rows
    from tests.support.settings_league import audit_rows, last_said, log_lines

    league = await _league(tmp_path)
    role_server(league.bot, **server)
    asked = await _ask_wanted(league)

    assert last_said(asked) == reply
    assert await change_rows(league.db_path) == []
    assert await _divisions(league.db_path) == _STANDING
    assert await audit_rows(league.db_path) == []
    assert await log_lines(league) == [_amend_refused(reply)]


@pytest.mark.parametrize("server", LOST_MEANWHILE)
async def test_a_division_s_new_role_is_not_judged_grantable_again_as_the_amendment_starts(
    tmp_path, server
):
    """[COR-ROL-009]: whether the bot can grant a role is judged as it is given and not again. The
    season is in Placements, holding Pro and Am. The manager runs `/division amend` of Pro with a
    role the bot can grant, and is acknowledged; before the queue runs it, an integration takes over
    the role, it is moved above the bot's highest, the bot loses Manage Roles, or the role is
    deleted from the server. The queue runs, and Pro has the role: the confirmation of placements
    judges it later."""
    from tests.support.change_queue import run_queue

    league = await _league(tmp_path)
    role_server(league.bot)
    await _ask_wanted(league)
    role_server(league.bot, **server)
    await run_queue(league.bot)

    assert await _divisions(league.db_path) == [("Pro", 1, WANTED), ("Am", 2, 556)]


# ---------------------------------------------------------------------------
# A deleted role replaced while the season is raced (#1111)
# ---------------------------------------------------------------------------
#
# Once the season is raced, `/division amend` replaces a role no longer on the server and changes
# nothing else, and gives the new role to every driver with a confirmed seat in the division, a
# job each [COR-DIV-030], naming in its reply and its line each it could not be given to
# [COR-DIV-031]. These run on `ongoing_league`'s season, holding Pro (tier 1, role 801), where Liam
# (101) and Marco (102) are seated, and Am (tier 2, role 802), where Conor (103) is.

_NOT_REPLACED = "#1111: a deleted role is not replaced once the season is raced"
_RACED_STANDING = [("Pro", 1, 801), ("Am", 2, 802)]
_PRO_S_ROLE_STANDS = (
    "❌ The role of division **Pro** is still on the server, so it cannot be changed while the "
    "season is being raced."
)
_SERVER_NOT_SEEN = (
    "❌ I cannot see the league's server just now, so I cannot tell whether the role of division "
    "**Pro** is gone. Try again in a moment."
)
_PRO_CANCELLED = "❌ Division **Pro** is cancelled, so its role cannot be replaced."


async def _raced_league(tmp_path, *, gone: bool = True):
    """`ongoing_league`'s season, its test driver Tester (104) seated at Golf in Am; with *gone*,
    Pro's role 801 deleted from the server."""
    from tests.support.season_league import PRO_ROLE, ongoing_league

    league = await ongoing_league(tmp_path, test_mode=True)
    if gone:
        league.roles_gone.add(PRO_ROLE)
    return league


async def _placed_in_pro(league, user_id: int) -> None:
    """The driver *user_id*, seated in Am, seated at Echo in Pro instead."""
    from tests.support.season_league import ECHO, PRO, profile_id

    await league.write(
        "UPDATE team_seats SET team_instance_id = ?, seat_number = 3 WHERE driver_profile_id = ?",
        ECHO, profile_id(user_id),
    )
    await league.write(
        "UPDATE driver_season_assignments SET division_id = ? WHERE driver_profile_id = ?",
        PRO, profile_id(user_id),
    )


async def _placed_unconfirmed_in_pro(league, user_id: int) -> None:
    """A driver of account *user_id*, placed at Echo in Pro, their placement not yet confirmed."""
    from tests.support.season_league import ECHO, PRO, SEASON_ID, profile_id

    await league.write(
        "INSERT INTO driver_profiles (id, discord_user_id, current_state) VALUES (?, ?, 'ASSIGNED')",
        profile_id(user_id), str(user_id),
    )
    await league.write(
        "INSERT INTO team_seats (team_instance_id, seat_number, driver_profile_id) "
        "VALUES (?, 4, ?)", ECHO, profile_id(user_id),
    )
    await league.write(
        "INSERT INTO driver_season_assignments (driver_profile_id, season_id, division_id, "
        "team_seat_id, committed) "
        "SELECT driver_profile_id, ?, ?, id, 0 FROM team_seats WHERE driver_profile_id = ?",
        SEASON_ID, PRO, profile_id(user_id),
    )


def _replaced_reply(given_to: int, *problems: str) -> str:
    """`/division amend`'s reply once Pro's deleted role is replaced, word for word: how many
    drivers were given the new one, then each it could not be given to, then the divisions."""
    refused = "".join(f"\n- {each}" for each in problems)
    return (
        f"✅ Division **Pro** amended. Its role is now <@&{WANTED}>, given to {given_to} driver(s)."
        + (f"\n⚠️ Done, but on Discord:{refused}" if problems else "")
        + "\n\n" + _listed([("Pro", 1, WANTED), ("Am", 2, 802)])
    )


def _replaced_line(given_to: int, *problems: str) -> str:
    """Its line in the log channel, word for word, its mentions in code."""
    return as_logged(_amend_line(
        "Pro", "role: Pro drivers (was <@&801>)", f"given to: {given_to} driver(s)",
        *(f"not done: {each}" for each in problems),
    ))


@pytest.mark.parametrize(
    "stage, status",
    [
        pytest.param("ONGOING", "ACTIVE", id="ongoing"),
        pytest.param("ONGOING_SIGNUPS", "ACTIVE", id="ongoing-signups"),
        pytest.param("ONGOING_PLACEMENTS", "ACTIVE", id="ongoing-placements"),
        pytest.param("ONGOING", "FINISHED", id="the-division-finished"),
    ],
)
@pytest.mark.xfail(strict=True, reason=_NOT_REPLACED)
async def test_a_deleted_role_is_replaced_while_the_season_is_raced(tmp_path, stage, status):
    """[COR-DIV-030], [COR-DIV-031]: nobody holds a deleted role, so its replacement is given to
    the drivers who had it. The season is ongoing, signups or placements being open again or not,
    Pro raced or finished, and Pro's role, 801, has been deleted from the server. Liam and Marco are
    seated in Pro, their placements confirmed; the test driver Tester is too; a driver 106 is placed
    there, their placement not yet confirmed; Conor is seated in Am. The manager runs `/division
    amend` of Pro with a new role alone, 870, "Pro drivers". They are acknowledged, and the queue
    runs the change. Pro has the role 870 and is otherwise as it was; one audit entry,
    `DIVISION_AMENDED`, by Admin, on Pro, stamped with the queue's clock, holds the division as it
    stood and as it stands; Liam and Marco are each given 870, each by a job of their own, and
    nobody else has a job, is given a role or has one taken; the log channel holds one line, naming
    the role, the one it replaced and the two drivers given it; and the reply says so and lists the
    season's divisions."""
    import json

    from tests.support.change_queue import run_queue, step_rows, stopped_job
    from tests.support.season_league import LIAM, MARCO, PRO, TEST_DRIVER
    from tests.support.settings_league import audit_rows, last_said, log_lines, said

    league = await _raced_league(tmp_path)
    await _placed_in_pro(league, TEST_DRIVER)
    await _placed_unconfirmed_in_pro(league, 106)
    await league.write("UPDATE seasons SET stage = ?", stage)
    await league.write("UPDATE divisions SET status = ? WHERE id = ?", status, PRO)
    asked = await _ask_wanted(league)
    assert said(asked)[0].startswith(acknowledged(_amending("Pro")))
    await run_queue(league.bot)

    assert await _divisions(league.db_path) == [("Pro", 1, WANTED), ("Am", 2, 802)]
    [entry] = await audit_rows(league.db_path)
    assert (entry["change_type"], entry["actor_id"], entry["division_id"]) == (
        "DIVISION_AMENDED", 4242, PRO
    )
    assert entry["old_value"] == {"name": "Pro", "tier": 1, "mention_role_id": 801}
    assert entry["new_value"] == {"name": "Pro", "tier": 1, "mention_role_id": WANTED}
    assert entry["timestamp"] == league.clock.now.isoformat()
    assert sorted(
        json.loads(row["payload"])["user_id"]
        for row in await step_rows(league.db_path) if row["name"] == "move_roles"
    ) == [LIAM, MARCO]
    assert league.granted == {LIAM: [WANTED], MARCO: [WANTED]}
    assert league.revoked == {}
    assert await log_lines(league) == [_replaced_line(2)]
    assert last_said(asked) == _replaced_reply(2)
    assert await stopped_job(league.db_path) is None


@pytest.mark.xfail(strict=True, reason=_NOT_REPLACED)
async def test_a_driver_the_replaced_role_could_not_be_given_to_is_named_and_the_queue_goes_on(
    tmp_path,
):
    """[COR-DIV-031], [COR-QUE-048]: a role Discord refuses a driver is given to them by hand, and
    holds up nobody else's. The season is ongoing and Pro's role, 801, has been deleted from the
    server. Liam, Marco and Conor are seated in Pro; Discord refuses to give Liam a role, and Conor
    has left the server. The manager runs `/division amend` of Pro with the new role 870, and the
    queue runs it. Pro has 870 and Marco is given it; the reply and the log channel's one line say
    that one driver was given it and name Liam as not given it, with the kind of fault; Conor is
    passed over, and named in neither; and the queue is not stopped."""
    import discord

    from tests.support.change_queue import http_error, run_queue, stopped_job
    from tests.support.season_league import CONOR, LIAM, MARCO
    from tests.support.settings_league import last_said, log_lines

    league = await _raced_league(tmp_path)
    await _placed_in_pro(league, CONOR)
    league.grant_fails[LIAM] = http_error(discord.Forbidden, status=403, text="Missing Permissions")
    league.absent.add(CONOR)
    asked = await _ask_wanted(league)
    await run_queue(league.bot)

    problem = (
        f"the role <@&{WANTED}> could not be given to <@{LIAM}>: Discord refused or failed a "
        "request from the bot"
    )
    assert await _divisions(league.db_path) == [("Pro", 1, WANTED), ("Am", 2, 802)]
    assert league.granted == {MARCO: [WANTED]}
    assert last_said(asked) == _replaced_reply(1, problem)
    assert await log_lines(league) == [_replaced_line(1, problem)]
    assert await stopped_job(league.db_path) is None


@pytest.mark.parametrize(
    "arranged, asked, reply",
    [
        pytest.param((), {"new_name": "Elite", "role": None}, _ROLE_ALONE, id="a-name"),
        pytest.param((), {"new_name": "Elite"}, _ROLE_ALONE, id="a-name-with-a-role"),
        pytest.param((), {"tier": 3}, _ROLE_ALONE, id="a-tier-with-a-role"),
        pytest.param("role-stands", {}, _PRO_S_ROLE_STANDS, id="the-role-still-on-the-server"),
        pytest.param(
            ("UPDATE divisions SET status = 'CANCELLED' WHERE name = 'Pro'",), {}, _PRO_CANCELLED,
            id="the-division-cancelled",
        ),
        pytest.param(
            ("UPDATE seasons SET stage = 'PENDING_COMPLETION'",), {}, _AMEND_NOT_NOW,
            id="the-season-pending-completion",
        ),
        pytest.param(
            ("UPDATE divisions SET status = 'CANCELLED' WHERE name = 'Am'",),
            {"role": 802}, refused_as_the_role_of("Am", 802), id="a-cancelled-division-s-role",
        ),
        pytest.param((), {"role": "managed"}, UNGRANTABLE[1].values[1],
                     id="a-role-the-bot-cannot-grant"),
        pytest.param((), {"name": "Rookie"}, "❌ Division `Rookie` not found.",
                     id="an-unknown-division"),
    ],
)
@pytest.mark.xfail(strict=True, reason=_NOT_REPLACED)
async def test_what_a_replacement_of_a_division_s_role_is_refused_while_the_season_is_raced(
    tmp_path, arranged, asked, reply
):
    """[COR-DIV-007], [COR-DIV-030]: once the season is raced a division's role is replaced only
    where it is gone from the server. The season is ongoing, holding Pro and Am, and Pro's role,
    801, has been deleted. The manager runs `/division amend` of Pro giving a new name alone; a new
    name, or a tier, with a new role; or a new role alone, 870: while 801 is still on the server;
    Pro being cancelled; the season being in Pending completion; the role being Am's, which is
    cancelled but holds its role until the season ends; the role being managed by an integration;
    or naming Rookie, which does not exist. They are refused at once, told why; nothing is asked of
    the queue, both divisions stand as they were, no role is given, no audit entry is written, and
    the log channel takes the refusal as its one line."""
    from tests.support.change_queue import change_rows
    from tests.support.settings_league import audit_rows, last_said, log_lines

    league = await _raced_league(tmp_path, gone=arranged != "role-stands")
    if arranged != "role-stands":
        await write_each(league.db_path, arranged)
    asked = {"role": WANTED, **asked}
    if asked["role"] == "managed":
        league._role(WANTED).managed = True
        league._role(WANTED).mention = f"<@&{WANTED}>"
        asked["role"] = WANTED
    if asked["role"] is not None:
        asked["role"] = _role(asked["role"], "Pro drivers")
    replied = await _ask_amend(league, **asked)

    assert last_said(replied) == reply
    assert await change_rows(league.db_path) == []
    assert await _divisions(league.db_path) == _RACED_STANDING
    assert league.granted == {}
    assert await audit_rows(league.db_path) == []
    assert await log_lines(league) == [_amend_refused(reply)]


@pytest.mark.parametrize(
    "meanwhile, reply",
    [
        pytest.param(
            ("UPDATE divisions SET status = 'CANCELLED' WHERE name = 'Pro'",), _PRO_CANCELLED,
            id="the-division-cancelled",
        ),
        pytest.param(
            ("UPDATE seasons SET stage = 'PENDING_COMPLETION'",), _AMEND_NOT_NOW,
            id="the-season-pending-completion",
        ),
        pytest.param(
            MADE_THE_LEAGUE_ADMIN_ROLE, refused_as("the league admin role"),
            id="the-role-made-the-league-admin-role",
        ),
    ],
)
@pytest.mark.xfail(strict=True, reason=_NOT_REPLACED)
async def test_a_replacement_of_a_division_s_role_is_judged_again_as_it_starts(
    tmp_path, meanwhile, reply
):
    """The season is ongoing and Pro's role, 801, has been deleted from the server. The manager runs
    `/division amend` of Pro with a new role, 870, and is acknowledged; before the queue runs it,
    Pro is cancelled, every division is done (the season Pending completion), or 870 is made the
    league admin role. The queue runs. The change is refused as it starts, in the words it would
    meet at the ask; Pro keeps 801, nobody is given a role, no audit entry is written, the log
    channel takes the refusal as its one line, and the queue is not stopped."""
    from tests.support.change_queue import change_rows, run_queue, stopped_job
    from tests.support.settings_league import audit_rows, last_said, log_lines

    league = await _raced_league(tmp_path)
    asked = await _ask_wanted(league)
    assert len(await change_rows(league.db_path)) == 1
    await write_each(league.db_path, meanwhile)
    await run_queue(league.bot)

    assert last_said(asked) == reply
    assert await _divisions(league.db_path) == _RACED_STANDING
    assert league.granted == {}
    assert await audit_rows(league.db_path) == []
    assert await log_lines(league) == [_amend_refused(reply)]
    assert await stopped_job(league.db_path) is None


@pytest.mark.xfail(strict=True, reason=_NOT_REPLACED)
async def test_a_second_replacement_queued_behind_the_first_is_refused_as_it_starts(tmp_path):
    """The role judged gone is the one the division has as the change starts, never the one it had
    at the ask, or a second replacement would sweep aside a role every driver has just been given.
    The season is ongoing and Pro's role, 801, has been deleted from the server. The manager runs
    `/division amend` of Pro with the new role 870, and, before the queue runs it, again with 871;
    both are acknowledged. The queue runs them. The first replaces the role, Liam and Marco being
    given 870; the second is refused as it starts, the role of Pro being on the server, and gives
    nobody 871. The log channel holds the first's line and then the refusal."""
    from tests.support.change_queue import change_rows, run_queue, stopped_job
    from tests.support.season_league import LIAM, MARCO
    from tests.support.settings_league import last_said, log_lines

    league = await _raced_league(tmp_path)
    first = await _ask_wanted(league)
    second = await _ask_wanted(league, 871)
    assert len(await change_rows(league.db_path)) == 2
    await run_queue(league.bot)

    assert last_said(first) == _replaced_reply(2)
    assert last_said(second) == _PRO_S_ROLE_STANDS
    assert await _divisions(league.db_path) == [("Pro", 1, WANTED), ("Am", 2, 802)]
    assert league.granted == {LIAM: [WANTED], MARCO: [WANTED]}
    assert await log_lines(league) == [_replaced_line(2), _amend_refused(_PRO_S_ROLE_STANDS)]
    assert await stopped_job(league.db_path) is None


@pytest.mark.xfail(strict=True, reason=_NOT_REPLACED)
async def test_a_replacement_is_refused_at_the_ask_alone_where_the_server_cannot_be_found(
    tmp_path,
):
    """[ARC-ERR-021]: with the league's server out of the bot's cache nobody can tell whether a
    division's role is gone, as `/bot base-role` and `/bot driver-role` have it. The season is
    ongoing and Pro's role, 801, has been deleted from the server. The manager runs `/division
    amend` of Pro with a new role, 870, while the server is out of the cache: they are refused at
    once, told that the bot cannot see the server and to try again, the log channel takes the
    refusal as its one line, and nothing is asked of the queue. The server is back, they run it again and are
    acknowledged, and the server drops out of the cache once more before the queue runs. The change
    is not refused as it starts, the ask having found the role gone: Pro has 870, and the queue is
    not stopped."""
    from tests.support.change_queue import change_rows, run_queue, stopped_job
    from tests.support.settings_league import last_said, log_lines

    league = await _raced_league(tmp_path)
    league.bot.get_guild.return_value = None
    refused = await _ask_wanted(league)
    assert last_said(refused) == _SERVER_NOT_SEEN
    assert await log_lines(league) == [_amend_refused(_SERVER_NOT_SEEN)]
    assert await change_rows(league.db_path) == []

    league.bot.get_guild.return_value = league.guild
    await _ask_wanted(league)
    assert len(await change_rows(league.db_path)) == 1
    league.bot.get_guild.return_value = None
    await run_queue(league.bot)

    assert await _divisions(league.db_path) == [("Pro", 1, WANTED), ("Am", 2, 802)]
    assert await stopped_job(league.db_path) is None


@pytest.mark.parametrize("raced", [False, True], ids=["in-placements", "while-raced"])
@pytest.mark.xfail(strict=True, reason=_ROLE_NOT_JUDGED)
async def test_a_division_amendment_s_save_refuses_a_role_made_the_league_admin_role_since_its_check(
    tmp_path, raced
):
    """`/bot admin-role` overtakes a stop on the league lane, so it may take a role after an
    amendment has passed its check. The season is in Placements, or ongoing with Pro's role deleted
    from the server. The manager runs `/division amend` of Pro with a new role, 870; the change's
    check passes as it starts, and 870 is made the league admin role before its save. The change
    ends refused in the words the ask would give, the log channel taking the refusal as its one
    line: Pro keeps its role, no audit entry is written, nobody is given the role, and the queue is
    not stopped."""
    from tests.core.test_team_changes import _check_then
    from tests.support.change_queue import run_queue, stopped_job
    from tests.support.settings_league import audit_rows, last_said, log_lines

    async def _taken(league) -> None:
        await write_each(league.db_path, MADE_THE_LEAGUE_ADMIN_ROLE)

    league = await (_raced_league(tmp_path) if raced else _league(tmp_path))
    standing = await _divisions(league.db_path)
    asked = await _ask_wanted(league)
    taken = _check_then(league, "core.division_amend", _taken)
    await run_queue(league.bot)

    reply = refused_as("the league admin role")
    assert taken == [True]
    assert last_said(asked) == reply
    assert await _divisions(league.db_path) == standing
    assert await audit_rows(league.db_path) == []
    assert await log_lines(league) == [_amend_refused(reply)]
    if raced:
        assert league.granted == {}
    assert await stopped_job(league.db_path) is None


# ---------------------------------------------------------------------------
# Asking for what already stands changes nothing, and says so (#482)
# ---------------------------------------------------------------------------
#
# The core specification's [COR-LOG-013]: a command that changes nothing because
# nothing was asked of it records that nothing was changed. No audit entry is written, since no
# value moved; the reply says nothing changed; and the log holds one line, in the success form,
# saying so. Only an exact match is nothing: "Pro" to "PRO" is a rename (above). The change is
# asked of the queue and acknowledged, and judged so as it runs.


async def test_renaming_a_division_to_its_own_name_changes_nothing(tmp_path):
    """Season #1 is being set up, in Placements, holding Pro and Am. The league manager Admin
    (4242) runs `/division rename` of Pro to Pro, is acknowledged, and the queue runs it. The
    reply is updated to say Pro is already named Pro and nothing was changed; Pro and Am stand as
    they were; no audit entry is written; and the log channel holds one line, in the success form,
    saying nothing changed because it already bears that name."""
    from tests.support.change_queue import run_queue
    from tests.support.settings_league import audit_rows, last_said, log_lines, said

    league = await _league(tmp_path)
    asked = await _ask_rename(league, "Pro", "Pro")
    await run_queue(league.bot)

    assert said(asked)[0].startswith(acknowledged(_renaming("Pro", "Pro")))
    assert last_said(asked) == "ℹ️ Division **Pro** is already named **Pro**. Nothing was changed."
    assert await _divisions(league.db_path) == _STANDING
    assert await audit_rows(league.db_path) == []
    assert await log_lines(league) == [
        f"{NAMED} | /division rename | Nothing changed\n"
        "  division: Pro\n"
        "  reason: it already bears that name"
    ]


@pytest.mark.parametrize(
    "asked",
    [
        pytest.param({"new_name": "Pro"}, id="its_own_name"),
        pytest.param({"tier": 1}, id="its_own_tier"),
        pytest.param({"role": 555}, id="its_own_role"),
        pytest.param({"new_name": "Pro", "tier": 1, "role": 555}, id="every_value_as_it_stands"),
    ],
)
async def test_amending_a_division_to_the_values_that_stand_changes_nothing(tmp_path, asked):
    """Season #1 is being set up, in Placements, holding Pro (tier 1, role 555) and Am. The league
    manager Admin (4242) runs `/division amend` of Pro to values it already holds: its own name,
    its own tier, its own role, or all three. They are acknowledged, and the queue runs it. The
    reply is updated to say Pro already holds those values and nothing was changed; Pro and Am
    stand as they were; no audit entry is written; and the log channel holds one line, in the
    success form, saying nothing changed because the values given are the ones it holds."""
    from tests.support.change_queue import run_queue
    from tests.support.settings_league import audit_rows, last_said, log_lines, said

    league = await _league(tmp_path)
    if "role" in asked:
        asked = {**asked, "role": _role(asked["role"])}
    replied = await _ask_amend(league, **asked)
    await run_queue(league.bot)

    assert said(replied)[0].startswith(acknowledged(_amending("Pro")))
    assert last_said(replied) == (
        "ℹ️ Division **Pro** already holds those values. Nothing was changed."
    )
    assert await _divisions(league.db_path) == _STANDING
    assert await audit_rows(league.db_path) == []
    assert await log_lines(league) == [
        f"{NAMED} | /division amend | Nothing changed\n"
        "  division: Pro\n"
        "  reason: the values given are the ones it holds"
    ]


# ---------------------------------------------------------------------------
# A division is named as it is named, not as it was typed (#482, F8)
# ---------------------------------------------------------------------------
#
# Rename and amend find the division without regard to case, so a manager may type `pro` for
# Pro. What the bot shows names it by its name [COR-DIV-005]: the acknowledgement, the reply and the
# log line name the division as it stands, never as the manager typed it.


@pytest.mark.parametrize(
    "command, done",
    [
        pytest.param("division rename", "renamed to", id="rename"),
        pytest.param("division amend", "amended", id="amend"),
        pytest.param("division delete", "deleted", id="delete"),
    ],
)
async def test_a_division_typed_in_another_case_is_named_as_it_is_named(tmp_path, command, done):
    """Season #1 is being set up, in Placements, holding Pro and Am. The league manager Admin
    (4242) runs `/division rename` of Pro to Elite, `/division amend` of Pro to tier 3, or
    `/division delete` of Pro, typing the division's name as `pro`, and the queue runs it. The
    acknowledgement names **Pro**; the reply's first line says it was renamed, amended or deleted,
    and names **Pro**; nothing the manager sees holds the word `pro`; and the one log line names
    the command and Pro, never `pro`."""
    from tests.support.change_queue import run_queue
    from tests.support.settings_league import last_said, log_lines, said

    league = await _league(tmp_path)
    if command == "division rename":
        asked = await _ask_rename(league, "pro", "Elite")
    elif command == "division amend":
        asked = await _ask_amend(league, "pro", tier=3)
    else:
        asked = await _ask_delete(league, "pro")
    await run_queue(league.bot)

    assert "**Pro**" in said(asked)[0]
    first = last_said(asked).splitlines()[0]
    assert done in first
    assert "**Pro**" in first
    seen = " ".join(said(asked))
    assert "pro" not in {word.strip("*`:,.()") for word in seen.split()}
    [line] = await log_lines(league)
    words = {word.strip("*`:,.()") for word in line.split()}
    assert f"/{command}" in line
    assert "Pro" in words
    assert "pro" not in words


def test_division_rename_describes_itself_as_a_placements_command():
    """`/division rename` runs in Placements alone, and the description Discord shows a manager
    beside the command says so, rather than "(setup only)": a season being set up but not yet in
    Placements refuses it."""
    assert DivisionCog.division_rename.description == (
        "Rename a division while the season is in placements."
    )


@pytest.mark.xfail(strict=True, reason=_STAGE_NOT_WIDENED)
def test_division_amend_describes_what_it_does_in_placements_and_once_the_season_is_raced():
    """`/division amend` changes a division in Placements, and once the season is raced replaces a
    role deleted from the server and nothing else (#1111): the description Discord shows a manager
    beside the command says both."""
    assert DivisionCog.division_amend.description == (
        "Amend a division in placements, or replace its deleted role while the season is raced."
    )


def test_division_delete_describes_itself_by_the_season():
    """No season has a stage called a "pending setup", so the description Discord shows a manager
    beside `/division delete` names the season the division is removed from."""
    assert DivisionCog.division_delete.description == (
        "Remove a division and all its rounds from the season."
    )


# ---------------------------------------------------------------------------
# /division delete, on the change queue (#283)
# ---------------------------------------------------------------------------
#
# As rename and amend: the command asks the change queue for a change of its own on the league's
# lane, the division named at the ask and judged by its id from then on, and the queue's
# acknowledgement is its reply. One save, stamped with the queue's clock, deletes the division and
# its rounds, hands their ids to the delete hooks so that each module deletes its own rows on the
# save's connection, and writes the audit entry recording the division as it stood and the log
# channel's line. The core specification's Divisions: a division in which a driver is placed is
# not deleted until every driver placed in it has been unassigned; it is refused, at the ask and
# again as the change starts, saying why and what to do [COR-DIV-018], the schema's
# rule standing behind the check.

#: `/division delete`'s refusal of a division with a driver placed in it [COR-DIV-018].
_A_DRIVER_PLACED = (
    "❌ A division with a driver placed in it cannot be deleted. Unassign its drivers first with "
    "`/driver unassign`."
)

#: Pro, holding one round, and Am, holding none, as `setup_league` takes them.
_PRO_WITH_A_ROUND = (
    ("Pro", 1, 555, (("NORMAL", "Silverstone Circuit", datetime(2026, 11, 1, 14, 0)),)),
    ("Am", 2, 556, ()),
)


def _deleting(name: str) -> str:
    """How the queue words `/division delete` of *name*."""
    return f"Deleting division **{name}**"


def _deleted(name: str, rows: list[tuple[str, int, int]]) -> str:
    """`/division delete`'s reply once saved, word for word: the divisions that remain listed."""
    return f"✅ Division **{name}** deleted.\n\n" + _listed(rows)


def _delete_line(name: str) -> str:
    """`/division delete`'s line in the log channel, word for word."""
    return f"{NAMED} | /division delete | Success\n  division: {name}"


async def _give_the_modules_rows(db_path: str) -> None:
    """Give each division an attendance configuration and each round a drawn weather phase: rows
    of other modules', which the delete hooks delete."""
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO attendance_division_config (division_id, rsvp_channel_id) "
            "SELECT id, '700' FROM divisions"
        )
        await db.execute(
            "INSERT INTO phase_results (round_id, phase_number, payload, created_at) "
            "SELECT id, 1, '{}', '2026-10-21T12:00:00' FROM rounds"
        )
        await db.commit()


async def _modules_rows(db_path: str) -> tuple[list[int], list[int]]:
    """The divisions holding an attendance configuration, and the rounds holding a drawn weather
    phase, by id."""
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT division_id FROM attendance_division_config ORDER BY division_id"
        )
        configured = [row[0] for row in await cursor.fetchall()]
        cursor = await db.execute("SELECT round_id FROM phase_results ORDER BY round_id")
        drawn = [row[0] for row in await cursor.fetchall()]
    return configured, drawn


async def _round_count(db_path: str) -> int:
    async with get_connection(db_path) as db:
        cursor = await db.execute("SELECT COUNT(*) FROM rounds")
        return (await cursor.fetchone())[0]


async def _place_a_driver_in_pro(db) -> None:
    """Place a driver in Pro, as a placement holds a seat: a team, its seat holding the driver,
    and the driver's assignment to the division pointing at the seat."""
    await db.execute(
        "INSERT INTO driver_profiles (id, discord_user_id, current_state) "
        "VALUES (6001, '6001', 'ACTIVE')"
    )
    cursor = await db.execute(
        "INSERT INTO team_instances (division_id, name, full_name) "
        "SELECT id, 'Alpha', 'Alpha Racing' FROM divisions WHERE name = 'Pro'"
    )
    team_id = cursor.lastrowid
    cursor = await db.execute(
        "INSERT INTO team_seats (team_instance_id, seat_number, driver_profile_id) "
        "VALUES (?, 1, 6001)",
        (team_id,),
    )
    await db.execute(
        "INSERT INTO driver_season_assignments "
        "(driver_profile_id, season_id, division_id, team_seat_id) "
        "SELECT 6001, season_id, id, ? FROM divisions WHERE name = 'Pro'",
        (cursor.lastrowid,),
    )


async def _placements(db_path: str) -> int:
    async with get_connection(db_path) as db:
        cursor = await db.execute("SELECT COUNT(*) FROM driver_season_assignments")
        return (await cursor.fetchone())[0]


async def test_a_division_delete_its_hooks_audit_entry_and_line_are_one_save(tmp_path):
    """The core specification's Divisions and its record of what changed. Season #1 is being set
    up, in Placements, holding Pro (tier 1, role 555), with one round, and Am (tier 2, role 556),
    with none; each division has an attendance configuration and Pro's round a drawn weather
    phase. The league admin Admin (4242) runs `/division delete` of Pro. They are answered at once
    with the queue's acknowledgement, "Deleting division **Pro**", naming its first job, and
    nothing is deleted until the queue runs the change, whose kind declares no confinement of its
    save, the delete hooks writing other modules' tables in it. Once it has, the season holds Am
    alone and no round; Pro's attendance configuration and its round's weather phase are gone,
    deleted by the hooks in the same save, and Am's configuration stands; one audit entry,
    `DIVISION_DELETED`, by Admin, on Pro, stamped with the queue's clock, records the division as
    it stood (Pro, tier 1, role 555) and nothing in its place; the log channel holds today's
    success line alone, naming Pro; and the acknowledgement is updated to today's reply, word for
    word, the remaining divisions listed."""
    from tests.support.change_queue import run_queue, step_rows
    from tests.support.settings_league import audit_rows, last_said, log_lines, said

    league = await setup_league(tmp_path, divisions=_PRO_WITH_A_ROUND)
    await _give_the_modules_rows(league.db_path)
    pro = await _division_id(league.db_path, "Pro")
    am = await _division_id(league.db_path, "Am")
    before = await _modules_rows(league.db_path)
    asked = await _ask_delete(league)

    first_job = (await step_rows(league.db_path))[0]["id"]
    assert said(asked)[0] == f"{acknowledged(_deleting('Pro'))} It begins with job #{first_job}."
    assert await _writes_of_the_change_queued(league.db_path) is None
    assert await _divisions(league.db_path) == _STANDING
    assert await _modules_rows(league.db_path) == before
    await run_queue(league.bot)

    assert await _divisions(league.db_path) == [("Am", 2, 556)]
    assert await _round_count(league.db_path) == 0
    assert await _modules_rows(league.db_path) == ([am], [])
    [entry] = await audit_rows(league.db_path)
    assert (entry["change_type"], entry["actor_id"], entry["division_id"]) == (
        "DIVISION_DELETED", 4242, pro
    )
    assert entry["old_value"] == {"name": "Pro", "tier": 1, "mention_role_id": 555}
    assert entry["new_value"] == {}
    assert entry["timestamp"] == NOW.isoformat()
    assert await log_lines(league) == [_delete_line("Pro")]
    assert last_said(asked) == _deleted("Pro", [("Am", 2, 556)])


async def test_a_failed_division_delete_deletes_nothing(tmp_path):
    """Season #1 is being set up, in Placements, holding Pro, with one round, and Am; each
    division has an attendance configuration and Pro's round a drawn weather phase. The league
    admin runs `/division delete` of Pro, and as the queue runs it the database fails writing the
    audit entry. Nothing of the change is saved, the delete, the hooks' deletes and the audit
    entry being one save: Pro, Am and Pro's round stand, so do the attendance configurations and
    the weather phase, no audit entry is written, and the log channel holds no success line. The
    league's lane stops at the job, as any failed job stops it. Once a league admin discards the
    stopped job, the reply says "Nothing was deleted: division **Pro** stands as it was. Run
    `/division delete` again."; and the lane is clear."""
    from tests.support.change_queue import discard_job, run_queue, stopped_job
    from tests.support.settings_league import audit_rows, fault_in, last_said, log_lines

    league = await setup_league(tmp_path, divisions=_PRO_WITH_A_ROUND)
    await _give_the_modules_rows(league.db_path)
    before = await _modules_rows(league.db_path)
    asked = await _ask_delete(league)
    with fault_in("leaguebot.framework.services.queue.change_queue.record_change_on"):
        await run_queue(league.bot)

    assert await _divisions(league.db_path) == _STANDING
    assert await _round_count(league.db_path) == 1
    assert await _modules_rows(league.db_path) == before
    assert await audit_rows(league.db_path) == []
    assert not any("| Success" in line for line in await log_lines(league))
    assert await stopped_job(league.db_path) is not None

    await discard_job(league.bot)

    assert last_said(asked) == _discarded("delete", "Pro")
    assert await stopped_job(league.db_path) is None


@pytest.mark.parametrize(
    "meanwhile, reply, after",
    [
        pytest.param(
            _approve_the_season,
            "❌ `/division delete` can only be used while the season is in placements.",
            _STANDING, id="the-season-approved",
        ),
        pytest.param(
            _delete_pro, "❌ Division `Pro` not found.", [("Am", 2, 556)],
            id="the-division-deleted",
        ),
        pytest.param(
            _replace_pro, "❌ Division `Pro` not found.", [("Am", 2, 556), ("Pro", 3, 557)],
            id="the-division-deleted-and-another-given-its-name",
        ),
    ],
)
async def test_a_division_delete_is_judged_again_as_it_starts(tmp_path, meanwhile, reply, after):
    """Season #1 is being set up, in Placements, holding Pro (tier 1, role 555) and Am (tier 2,
    role 556). The league admin runs `/division delete` of Pro and is acknowledged; before the
    queue runs it, the season is approved and under way, Pro is deleted, or Pro is deleted and
    another division named Pro is added at tier 3 with role 557. The queue runs. The delete is
    refused as it starts, in the words it would meet at the ask, its acknowledgement updated to
    them; the division judged is the one named at the ask, so that a division given its name
    since is never deleted in its place. The divisions stand as the meanwhile left them, no audit
    entry is written, the log channel holds the refusal alone, and the queue is not stopped."""
    from tests.support.change_queue import run_queue, stopped_job
    from tests.support.settings_league import audit_rows, last_said, log_lines

    league = await _league(tmp_path)
    refused = await _ask_delete(league)
    async with get_connection(league.db_path) as db:
        await meanwhile(db)
        await db.commit()
    await run_queue(league.bot)

    assert last_said(refused) == reply
    assert await _divisions(league.db_path) == after
    assert await audit_rows(league.db_path) == []
    assert await log_lines(league) == [refusal_line(_DELETE, reply)]
    assert await stopped_job(league.db_path) is None


async def test_a_division_delete_asked_again_while_it_waits_is_refused_as_a_repeat(tmp_path):
    """The core specification's "How a change is carried out": a request repeating a change that
    has not started, with nothing else asked for since on its lane, is refused, saying so. Season #1
    is being set up, in Placements, holding Pro and Am. The league admin runs `/division delete`
    of Pro and is acknowledged; before the queue runs it, they run it again. The second is refused
    at once, in the queue's words, as a change already asked for and not yet started, and the log
    channel takes that refusal as a line; only the one change is queued. The queue runs it: Pro is
    deleted once, with its one audit entry, and the log channel holds the refusal and then the
    success line."""
    from tests.support.change_queue import change_rows, run_queue
    from tests.support.settings_league import audit_rows, log_lines, said

    league = await _league(tmp_path)
    first, repeat = await _ask_delete(league), await _ask_delete(league)

    assert said(first)[0].startswith(acknowledged(_deleting("Pro")))
    assert said(repeat) == [repeated(_deleting("Pro"))]
    assert len(await change_rows(league.db_path)) == 1
    await run_queue(league.bot)

    assert await _divisions(league.db_path) == [("Am", 2, 556)]
    assert len(await audit_rows(league.db_path)) == 1
    assert await log_lines(league) == [
        refusal_line(_DELETE, repeated(_deleting("Pro"))), _delete_line("Pro")
    ]


@pytest.mark.parametrize("when", ["at-the-ask", "as-it-starts"])
async def test_deleting_a_division_with_a_placed_driver_is_refused(tmp_path, when):
    """The core specification's Divisions: a division in which a driver is placed shall not be
    deleted until every driver placed in it has been unassigned. Season #1 is being set up, in
    Placements, holding Pro and Am. A driver is placed in Pro, in a seat of its team Alpha, either
    before the league admin runs `/division delete` of Pro, or after they run it and before the
    queue runs it. The delete is refused, saying why and what to do: at
    once, nothing being asked of the queue, or as the change starts, its acknowledgement updated
    to the refusal. It is a refusal, not the bot's fault reply: Pro, Am and the placement stand, no
    audit entry is written, the log channel holds the refusal alone, and the queue is not
    stopped."""
    from tests.support.change_queue import change_rows, run_queue, stopped_job
    from tests.support.settings_league import audit_rows, last_said, log_lines, said

    league = await _league(tmp_path)
    if when == "at-the-ask":
        async with get_connection(league.db_path) as db:
            await _place_a_driver_in_pro(db)
            await db.commit()
        refused = await _ask_delete(league)
        assert said(refused) == [_A_DRIVER_PLACED]
        assert await change_rows(league.db_path) == []
    else:
        refused = await _ask_delete(league)
        async with get_connection(league.db_path) as db:
            await _place_a_driver_in_pro(db)
            await db.commit()
        await run_queue(league.bot)
        assert last_said(refused) == _A_DRIVER_PLACED
        assert await stopped_job(league.db_path) is None

    assert await _divisions(league.db_path) == _STANDING
    assert await _placements(league.db_path) == 1
    assert await audit_rows(league.db_path) == []
    assert await log_lines(league) == [refusal_line(_DELETE, _A_DRIVER_PLACED)]


@pytest.mark.parametrize(
    "arranged, name, reply",
    [
        pytest.param(
            {"raced": True}, "Pro",
            "❌ `/division delete` can only be used while the season is in placements.",
            id="a_season_being_raced_and_none_being_set_up",
        ),
        *(
            pytest.param(
                {"stage": stage}, "Pro",
                "❌ `/division delete` can only be used while the season is in placements.",
                id=f"before_placements_{stage.lower()}",
            )
            for stage in ("CONFIGURATION", "WAITING", "SIGNUPS")
        ),
        pytest.param(
            {}, "Elite", "❌ Division `Elite` not found.", id="an_unknown_division",
        ),
    ],
)
async def test_every_division_delete_refusal_is_recorded(tmp_path, arranged, name, reply):
    """The core specification's record of what changed: a refusal is one line naming the member,
    what was refused and why. Season #1 is being set up, in Placements, holding Pro (tier 1, role
    555) and Am (tier 2, role 556), unless the case says otherwise. The league admin Admin (4242)
    runs `/division delete` with one thing wrong: the season approved and under way, so that none
    is being set up; the season still in configuration, waiting or signups; or naming division
    Elite, which does not exist. The member gets today's reply word for word and nothing else,
    nothing is asked of the change queue, Pro and Am stand as they were, no audit entry is written,
    and the log channel gets exactly one line, "⛔ `/division delete` refused for Admin
    (`<@4242>`) — " and the reply's words. A driver placed in the division is refused so too, and
    is tested above."""
    from tests.support.change_queue import change_rows
    from tests.support.settings_league import audit_rows, log_lines, said

    league = await _league(tmp_path, **arranged)
    replied = await _ask_delete(league, name)

    assert said(replied) == [reply]
    assert await change_rows(league.db_path) == []
    assert await _divisions(league.db_path) == _STANDING
    assert await audit_rows(league.db_path) == []
    assert await log_lines(league) == [refusal_line(_DELETE, reply)]


# ---------------------------------------------------------------------------
# /division cancel
# ---------------------------------------------------------------------------


async def test_cancelling_asks_the_queue_with_the_division(tmp_path):
    """A season being raced (season 4) holds division Pro. The manager runs /division cancel on
    it, and is offered a private panel whose text ends "**This cannot be undone.**", with
    "🗑️ Cancel the division" beside "Keep it", which lapses after two minutes; the text names
    **Pro**, and the panel is the bot's shared confirm-or-keep panel (`AskOnConfirmView`); nothing
    is asked yet. The manager presses "🗑️ Cancel the division": the panel closes reading
    "✅ Confirmed. The outcome follows." and the change queue is asked, once, for a division's cancellation
    (`season.division.cancel`) naming the division by id and name with the season's number, as
    the manager's `/division cancel`, through the press. Neither the command nor the press removes
    the rounds' timed work or records the division cancelled: the change does both when it
    runs."""
    db_path = await _make_db(tmp_path, status="ACTIVE", name="cancel_ok")
    cog = _make_cog(db_path)
    interaction = _as_discord(_run_by_the_manager(cog, "division cancel"))

    await _cancel(cog, interaction)
    await _settle()

    from leaguebot.framework.services.posting.one_shot_view import AskOnConfirmView

    text, view = _offered(interaction)
    assert text.endswith("**This cannot be undone.**"), text
    assert "**Pro**" in text, text
    assert isinstance(view, AskOnConfirmView)
    assert view.confirm.label == "🗑️ Cancel the division"
    assert view.cancel.label == "Keep it"
    assert view.timeout == 120
    assert _changes_asked(cog) == []

    press = _pressed_by_the_manager(cog)
    await view.confirm.callback(press)
    await _settle()

    closed = press.response.edit_message.await_args
    assert closed.kwargs["content"] == "✅ Confirmed. The outcome follows.", closed
    assert closed.kwargs["view"] is None

    kind, payload = _asked(cog)
    assert kind == "season.division.cancel"
    assert payload == {"division_id": DIVISION_ID, "division_name": "Pro", "season_number": 4}
    call = _changes_asked(cog)[0]
    assert call.kwargs["interaction"] is press
    assert call.kwargs["what"] == "`/division cancel`"
    cog.bot.round_jobs.cancel_round.assert_not_called()
    cog.bot.round_jobs.cancel_rounds.assert_not_called()
    cog.bot.season_service.cancel_division.assert_not_awaited()


async def test_an_archived_season_cannot_be_cancelled_into(tmp_path):
    """A COMPLETED season is the league's record of what happened, and cancelling a division
    inside one would rewrite a result already published."""
    db_path = await _make_db(tmp_path, status="ACTIVE", name="cancel_archived")
    cog = _make_cog(db_path, immutable=True)
    interaction = _interaction()

    await _cancel(cog, interaction)

    assert "archived" in _replied(interaction)
    cog.bot.change_queue.ask.assert_not_awaited()


async def test_the_cancellation_is_never_deferred(tmp_path):
    """The manager (Manager, id 77) runs /division cancel on Pro twice. The first time they press
    "Keep it" on the panel: it closes reading "↩️ Kept. Nothing was done from this confirmation.",
    the log channel records "↩️ `/division cancel` cancelled by `Manager` (<@77>)" and beneath it
    names Pro as the division to run the command for again (#979), and nothing is asked of the
    change queue. The second time they press "🗑️ Cancel the division", and the cancellation is
    asked of the queue, once. Nothing is deferred, neither command nor press: the panel answers
    the command, closes in place on the press, and the queue's acknowledgement, naming the
    change's first job, is the response to the press."""
    db_path = await _make_db(tmp_path, status="ACTIVE", name="cancel_defer")
    cog = _make_cog(db_path)
    kept = _as_discord(_run_by_the_manager(cog, "division cancel"))

    await _cancel(cog, kept)
    await _settle()
    _text, view = _offered(kept)
    keeping = _pressed_by_the_manager(cog)
    await view.cancel.callback(keeping)
    await _settle()

    closed = keeping.response.edit_message.await_args
    assert closed.kwargs["content"] == "↩️ Kept. Nothing was done from this confirmation."
    assert closed.kwargs["view"] is None
    assert _changes_asked(cog) == []
    assert _logged(cog) == [
        f"↩️ `/division cancel` cancelled by `Manager` (<@{ACTOR_ID}>)"
        "\n  Nothing was done from this confirmation. "
        "Run `/division cancel` for Pro again if it is still needed."
    ]

    allowed = _as_discord(_run_by_the_manager(cog, "division cancel"))
    press = await _cancel_pressed(cog, allowed)

    for interaction in (kept, keeping, allowed, press):
        interaction.response.defer.assert_not_awaited()
    assert len(_changes_asked(cog)) == 1


async def test_a_division_cancel_left_to_lapse_asks_nothing(tmp_path):
    """The manager (Manager, id 77) runs /division cancel on Pro, is offered its panel, and leaves
    it to lapse. The panel closes saying nothing was done from it and to run `/division cancel`
    for Pro again if it is still needed; the log channel records "⌛ `/division cancel` lapsed
    unconfirmed (started by `Manager` (<@77>))" with the same beneath it (#979); and nothing is asked
    of the change queue: the division's rounds keep their timed work and the division is not
    recorded cancelled."""
    db_path = await _make_db(tmp_path, status="ACTIVE", name="cancel_lapse")
    cog = _make_cog(db_path)
    interaction = _as_discord(_run_by_the_manager(cog, "division cancel"))
    interaction.edit_original_response = AsyncMock()

    await _cancel(cog, interaction)
    await _settle()
    _text, view = _offered(interaction)
    await view.on_timeout()
    await _settle()

    closed = interaction.edit_original_response.await_args
    assert closed.kwargs["content"] == (
        "⏱️ This confirmation lapsed. Nothing was done from it. "
        "Run `/division cancel` for Pro again if it is still needed."
    ), closed
    assert closed.kwargs["view"] is None
    assert _changes_asked(cog) == []
    assert _logged(cog) == [
        f"⌛ `/division cancel` lapsed unconfirmed (started by `Manager` (<@{ACTOR_ID}>))"
        "\n  Nothing was done from this confirmation. "
        "Run `/division cancel` for Pro again if it is still needed."
    ]
    cog.bot.round_jobs.cancel_round.assert_not_called()
    cog.bot.round_jobs.cancel_rounds.assert_not_called()
    cog.bot.season_service.cancel_division.assert_not_awaited()


@pytest.mark.parametrize("stage_name", ["PLACEMENTS", "PENDING_COMPLETION"])
async def test_a_division_is_cancelled_only_while_the_season_is_ongoing(tmp_path, stage_name):
    """Issue #220: in Pending completion every division is already done."""
    from types import SimpleNamespace as _NS

    db_path = await _make_db(tmp_path, status="ACTIVE", name=f"cancel_{stage_name}")
    cog = _make_cog(db_path, season=_NS(id=SEASON_ID, status="ACTIVE", stage=SeasonStage(stage_name)))
    interaction = _interaction()

    await _cancel(cog, interaction)

    assert "only while the season is ongoing" in _replied(interaction)
    cog.bot.change_queue.ask.assert_not_awaited()


def _as_discord(interaction):
    """Make *interaction* read as Discord's does: not answered until the command replies or
    defers, and answered from then on."""
    answered = {"done": False}

    async def _answer(*_args, **_kwargs):
        answered["done"] = True

    interaction.response.is_done = MagicMock(side_effect=lambda: answered["done"])
    interaction.response.send_message = AsyncMock(side_effect=_answer)
    interaction.response.defer = AsyncMock(side_effect=_answer)
    return interaction


async def _cancel_elite(cog, interaction):
    return await _cancel(cog, interaction, name="Elite")


@pytest.mark.parametrize(
    "run, arranged, reply",
    [
        pytest.param(
            _cancel, {"season": None},
            "❌ `/division cancel` is available only while the season is ongoing.",
            id="no_season_being_raced",
        ),
        pytest.param(
            _cancel,
            {"season": SimpleNamespace(
                id=SEASON_ID, status="ACTIVE", stage=SeasonStage.PENDING_COMPLETION,
                season_number=4,
            )},
            "❌ `/division cancel` is available only while the season is ongoing.",
            id="a_season_pending_completion",
        ),
        pytest.param(
            _cancel, {"immutable": True},
            "❌ This season is archived (COMPLETED) and cannot be modified.",
            id="an_archived_season",
        ),
        pytest.param(
            _cancel_elite, {},
            "❌ Division `Elite` not found.",
            id="an_unknown_division",
        ),
    ],
)
async def test_every_division_cancel_refusal_is_recorded(tmp_path, run, arranged, reply):
    """A season being raced holds division Pro, unless the case says otherwise. The admin (the
    manager here, id 77) runs /division cancel on Pro and is refused before the change queue is
    asked and before any panel is offered, in four cases: with no season being raced (there
    is no running division to stand down; in setup `/division delete` is the one that applies); on a
    season whose divisions are all done (pending completion); on a season archived as completed;
    and naming division Elite, which does not exist. The member gets today's reply word for word
    and nothing else; nothing is deferred and nothing asked of the queue. The log channel gets
    exactly one line, "⛔ `/division cancel` refused for `Manager` (<@77>) — " and the reply's
    words. A division already cancelled is refused by the change's check, and is tested in
    `test_division_cancel_change.py`."""
    db_path = await _make_db(tmp_path, status="ACTIVE")
    cog = _make_cog(db_path, **arranged)
    interaction = _as_discord(_run_by_the_manager(cog, "division cancel"))

    await run(cog, interaction)

    interaction.response.send_message.assert_awaited_once_with(reply, ephemeral=True)
    interaction.followup.send.assert_not_awaited()
    interaction.response.defer.assert_not_awaited()
    cog.bot.change_queue.ask.assert_not_awaited()
    assert _logged(cog) == [
        f"⛔ `/division cancel` refused for `Manager` (<@{ACTOR_ID}>) — {reply[2:]}"
    ]


# ---------------------------------------------------------------------------
# /division cancel names the division as it is named (#482, F9)
# ---------------------------------------------------------------------------
#
# The division is found without regard to case, so a manager may type `pro` for Pro. What the bot
# shows names it by its name [COR-DIV-005]: the reply and the log line name the division as it stands,
# never as the manager typed it, as rename and amend do.


@pytest.mark.parametrize(
    "arranged",
    [
        pytest.param({}, id="cancelled"),
    ],
)
async def test_a_division_cancelled_as_typed_in_another_case_is_named_as_it_is_named(
    tmp_path, arranged
):
    """A season being raced holds division Pro. The manager (id 77) runs /division cancel,
    typing the division's name as 'pro', and presses the act's button on the panel it offers.
    The change asked of the queue names the
    division as it is named, Pro, and nowhere 'pro', so the acknowledgement, the reply and the
    log line the change writes from it do too. The refusal of Pro already cancelled, typed so, is
    the change's check's, and is tested in `test_division_cancel_change.py`."""
    db_path = await _make_db(tmp_path, status="ACTIVE")
    cog = _make_cog(db_path, **arranged)
    interaction = _as_discord(_run_by_the_manager(cog, "division cancel"))

    await _cancel_pressed(cog, interaction, name="pro")

    _kind, payload = _asked(cog)
    assert payload["division_name"] == "Pro", payload
    assert "pro" not in {str(value) for value in payload.values()}, payload


@pytest.mark.parametrize("second", [
    pytest.param("Pro"),
    "Am",
])
async def test_a_division_cancel_run_again_replaces_only_the_same_division_s_panel(
    tmp_path, second
):
    """The manager runs /division cancel on Pro and answers nothing, and another manager, Sam,
    runs it. On Pro, the first panel closes in place saying a newer confirmation has replaced it,
    and Sam's stays live; on Am, another division, both stay live (#922)."""
    from tests.support.change_queue import (
        another_manager,
        assert_both_stand,
        assert_only_the_newer_stands,
    )

    cog = _make_cog(
        await _make_db(tmp_path, status="ACTIVE", name="cancel_again"),
        divisions=[_division(), _division("Am", 2, id=DIVISION_ID + 1)],
    )
    offered = []
    for name, user in (("Pro", None), (second, another_manager())):
        interaction = _as_discord(_run_by_the_manager(cog, "division cancel"))
        interaction.user = user or interaction.user
        interaction.edit_original_response = AsyncMock()
        await _cancel(cog, interaction, name=name)
        await _settle()
        offered.append((_offered(interaction)[1], interaction.edit_original_response))
    (first, first_edit), (last, last_edit) = offered

    if second == "Pro":
        assert_only_the_newer_stands(first, last, first_edit)
    else:
        assert_both_stand(first, last, first_edit, last_edit)
