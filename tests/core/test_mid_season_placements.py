"""Confirming placements mid-season, in Ongoing, placements (issue #220).

The drivers of a window closed mid-season are placed uncommitted. Confirming them is asked of the
change queue (#439, slice 8, Part B): the press is answered at once, refused there where the
season no longer places drivers, a signup is unsettled, a channel is missing or the images cannot
be drawn, and otherwise asks `season.placements.confirm`, which commits them, returns the season
to Ongoing, grants each their division's and team's roles and posts each affected lineup
(`test_mid_season_confirm_change.py`). The review is refused in the other ongoing stages.
"""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from leaguebot.core.cogs.season_cog import SeasonCog
from leaguebot.framework.db.database import get_connection
from leaguebot.core.models.season import SeasonStage
from leaguebot.core.services.drivers.placement_service import PlacementService
from tests.support.change_queue import acknowledgement
from tests.support.review_workflows import (
    placement_faults,
    record_review_views,
    run_workflow,
    sign_up_division_channel_faults_read,
    sign_up_driver_names_read,
)
from tests.support.season_league import PLACEMENTS_CONFIRM_KIND as KIND
from tests.support.channel_faults import answer_attachments, server_holding
from tests.support.setup_reads import hold_setup
from tests.support.undecorate import undecorate
from tests.attendance.test_uncommitted_drivers_outside_attendance import (
    DIVISION_ID,
    SERVER_ID,
    db_path,  # noqa: F401 — the fixture
)
from tests.support.switches import answer_switch


def _service(db_path) -> PlacementService:
    """The placement service on *db_path*: it lists placements, and grants and posts nothing."""
    return PlacementService(db_path)


# ── The service ────────────────────────────────────────────────────────────────────


async def test_the_uncommitted_placements_are_listed(db_path):
    """The drivers the mid-season review asks to confirm, by division in tier order, then by team
    alphabetically by full name ignoring case, the reserve team last, then by driver (#909). In the
    fixture's Pro, made tier 2, 1002 of Alpha is not yet confirmed. Placed unconfirmed beside them
    are 1006 in a team whose shorthand is "Zed" and whose full name is "aardvark Racing", 1007 with
    no seat, 1009 and then 1008 in Tango, 1010 in the reserve team, and 1011 in "Zulu", of Semi,
    a division made after Pro and of tier 1. Zulu's 1011 is first, though its division was made
    last and its team's name is the last of them; then Pro's: 1007, of no team, aardvark Racing's,
    Alpha's, Tango's two, and the reserve team's."""
    semi = DIVISION_ID + 1
    async with get_connection(db_path) as db:
        await db.execute("UPDATE divisions SET tier = 2 WHERE id = ?", (DIVISION_ID,))
        await db.execute(
            "INSERT INTO divisions (id, season_id, name, mention_role_id, tier, status) "
            "VALUES (?, 1, 'Semi', 2, 1, 'ACTIVE')",
            (semi,),
        )
        for team_id, division_id, name, full_name, is_reserve in (
            (11, DIVISION_ID, "Res", "Reserves", 1),
            (12, DIVISION_ID, "Zed", "aardvark Racing", 0),
            (13, DIVISION_ID, "Tango", "Tango", 0),
            (14, semi, "Zulu", "Zulu", 0),
        ):
            await db.execute(
                "INSERT INTO team_instances (id, division_id, name, full_name, max_seats, "
                "is_reserve) VALUES (?, ?, ?, ?, 2, ?)",
                (team_id, division_id, name, full_name, is_reserve),
            )
        await db.executemany(
            "INSERT INTO team_seats (id, team_instance_id, seat_number) VALUES (?, ?, ?)",
            [(110, 11, 1), (120, 12, 1), (130, 13, 1), (131, 13, 2), (140, 14, 1)],
        )
        for profile_id, uid, division_id, seat_id in (
            (6, "1006", DIVISION_ID, 120), (7, "1007", DIVISION_ID, None),
            (9, "1009", DIVISION_ID, 130), (8, "1008", DIVISION_ID, 131),
            (10, "1010", DIVISION_ID, 110), (11, "1011", semi, 140),
        ):
            await db.execute(
                "INSERT INTO driver_profiles (id, discord_user_id, current_state) "
                "VALUES (?, ?, 'ASSIGNED')",
                (profile_id, uid),
            )
            await db.execute(
                "INSERT INTO driver_season_assignments "
                "(driver_profile_id, season_id, division_id, team_seat_id, committed) "
                "VALUES (?, 1, ?, ?, 0)",
                (profile_id, division_id, seat_id),
            )
        await db.commit()

    placements = await _service(db_path).uncommitted_placements(1)

    assert [(p["discord_user_id"], p["team_name"]) for p in placements] == [
        ("1011", "Zulu"), ("1007", None), ("1006", "Zed"), ("1002", "Alpha"),
        ("1008", "Tango"), ("1009", "Tango"), ("1010", "Res"),
    ]


async def test_a_division_s_lineup_is_its_assigned_drivers_by_team(db_path):
    """The lineup the season review shows, read of the placements service (#283). Beside the
    fixture's Alpha (1001 committed, 1002 uncommitted, 1003 seated with no placement), a reserve
    team holds test driver 1004 shown as "Tester", 1005 holds a placement in Alpha but is
    no longer assigned, 1006 drives for "aardvark Racing", whose shorthand is "Zed", and 1007 for
    "Tango". The lineup is every assigned driver with a placement, committed or not, by team
    and then by driver, the teams alphabetically by full name ignoring case and the reserve team
    last (#909): aardvark Racing, Alpha, Tango, Reserves. Each carries the team's full name,
    whether it is the reserve team, and the test driver's display name."""
    async with get_connection(db_path) as db:
        for team_id, name, full_name, is_reserve in (
            (11, "Res", "Reserves", 1), (12, "Zed", "aardvark Racing", 0),
            (13, "Tango", "Tango", 0),
        ):
            await db.execute(
                "INSERT INTO team_instances (id, division_id, name, full_name, max_seats, "
                "is_reserve) VALUES (?, ?, ?, ?, 3, ?)",
                (team_id, DIVISION_ID, name, full_name, is_reserve),
            )
        for profile_id, uid, state, test_name, team, seat in (
            (4, "1004", "ASSIGNED", "Tester", 11, 1),
            (5, "1005", "NOT_SIGNED_UP", None, 10, 5),
            (6, "1006", "ASSIGNED", None, 12, 1),
            (7, "1007", "ASSIGNED", None, 13, 1),
        ):
            await db.execute(
                "INSERT INTO driver_profiles (id, discord_user_id, current_state, "
                "is_test_driver, test_display_name) VALUES (?, ?, ?, ?, ?)",
                (profile_id, uid, state, int(test_name is not None), test_name),
            )
            cursor = await db.execute(
                "INSERT INTO team_seats (team_instance_id, seat_number, driver_profile_id) "
                "VALUES (?, ?, ?)",
                (team, seat, profile_id),
            )
            await db.execute(
                "INSERT INTO driver_season_assignments "
                "(driver_profile_id, season_id, division_id, team_seat_id, committed) "
                "VALUES (?, 1, ?, ?, 1)",
                (profile_id, DIVISION_ID, cursor.lastrowid),
            )
        await db.commit()

    lineup = await PlacementService(db_path).division_lineup(DIVISION_ID)

    assert [
        (
            r["discord_user_id"], r["team_name"], bool(r["is_reserve"]),
            bool(r["is_test_driver"]), r["test_display_name"],
        )
        for r in lineup
    ] == [
        ("1006", "aardvark Racing", False, False, None),
        ("1001", "Alpha", False, False, None),
        ("1002", "Alpha", False, False, None),
        ("1007", "Tango", False, False, None),
        ("1004", "Reserves", True, True, "Tester"),
    ]


# ── The command ────────────────────────────────────────────────────────────────────

#: The gates a test stands in, each a function of `approval_checks` that the review command and
#: the confirmation's workflow call alike.
_GATES = (
    "placement_confirmation_faults", "mid_season_configuration_faults",
    "image_configuration_faults", "team_name_problems",
)


@contextmanager
def _gates_of(cog):
    """Each gate *cog* stands in for, patched on `approval_checks` for as long as it is held."""
    from leaguebot.core.services.seasons import approval_checks

    with ExitStack() as stack:
        for gate in _GATES:
            if gate in vars(cog):
                stack.enter_context(patch.object(approval_checks, gate, vars(cog)[gate]))
        yield


async def _confirm(cog, interaction, **given) -> bool:
    """Press ✅ Confirm placements: the confirmation's workflow, handed *cog*'s bot's services and
    *given* as the press's own particulars, the gates *cog* stands in for on `approval_checks`."""
    with _gates_of(cog):
        return await run_workflow(
            "confirm_mid_season_placements", cog.bot, interaction, **given
        )


async def _mid_season_faults(cog) -> list[str]:
    """The configuration checks confirming mid-season placements repeats, handed the league's
    modules and its drawing."""
    from leaguebot.core.services.seasons import approval_checks

    with _gates_of(cog):
        return await approval_checks.mid_season_configuration_faults(
            cog.bot.module_service, cog.bot.image_drawing
        )


def _cog(db_path, stage: SeasonStage) -> SeasonCog:
    cog = SeasonCog.__new__(SeasonCog)
    cog.bot = MagicMock()
    cog.bot.db_path = db_path
    hold_setup(cog.bot.season_service, None)
    season = SimpleNamespace(id=1, season_number=1, stage=stage)
    cog.bot.season_service.get_confirmed_season = AsyncMock(return_value=season)
    cog.bot.output_router.post_log = AsyncMock()
    cog.bot.change_queue.ask = AsyncMock()
    # No module on: the season's lineup and calendar channels are the only ones it posts to.
    answer_switch(cog.bot.module_service, "weather", False)
    answer_switch(cog.bot.module_service, "results", False)
    answer_switch(cog.bot.module_service, "attendance", False)
    answer_switch(cog.bot.module_service, "images", False)
    # The calendar's and the lineup's own gates, asked through the drawing rather than the bot's
    # services directly (#283); each defaults to the same "not drawn" answer the module being off
    # gave.
    cog.bot.image_drawing.calendar_wanted = AsyncMock(return_value=False)
    cog.bot.image_drawing.lineup_wanted = AsyncMock(return_value=False)
    # No picture attaches a file, so no channel needs Attach Files.
    answer_attachments(cog.bot.image_drawing)
    sign_up_driver_names_read(cog.bot)
    sign_up_division_channel_faults_read(cog.bot)
    return cog


def _interaction():
    """Manager 42's interaction on the league's server, which holds every channel and role."""
    interaction = MagicMock()
    interaction.guild = server_holding()
    interaction.guild_id = SERVER_ID
    interaction.user.id = 42
    interaction.response.defer = AsyncMock()
    interaction.response.send_message = AsyncMock()
    interaction.followup.send = AsyncMock()
    return interaction


def _pressing():
    """A press of ✅ Confirm placements in channel 610, not yet answered: answering it, by its
    response or by deferring, marks it answered, as Discord's does."""
    interaction = _interaction()
    interaction.channel_id = 610
    interaction.message = None
    answered = {"done": False}

    async def _answer(*_args, **_kwargs):
        answered["done"] = True

    interaction.response.defer = AsyncMock(side_effect=_answer)
    interaction.response.send_message = AsyncMock(side_effect=_answer)
    interaction.response.is_done = MagicMock(side_effect=lambda: answered["done"])
    return interaction


def _asked(cog) -> list[dict]:
    """The payload of every confirmation of placements the cog asked of the change queue."""
    return [call.args[1] for call in cog.bot.change_queue.ask.await_args_list
            if call.args and call.args[0] == KIND]


async def _uncommitted(db_path) -> list[str]:
    return [p["discord_user_id"] for p in await _service(db_path).uncommitted_placements(1)]


@pytest.mark.parametrize("stage", [SeasonStage.ONGOING, SeasonStage.ONGOING_SIGNUPS])
async def test_the_review_is_refused_in_the_other_ongoing_stages(db_path, stage):
    cog = _cog(db_path, stage)
    interaction = _interaction()
    interaction.response.is_done = MagicMock(return_value=False)

    await undecorate(SeasonCog.season_review)(cog, interaction)

    assert "only be reviewed while the season is in placements" in (
        interaction.response.send_message.await_args.args[0]
    )


async def test_confirming_returns_the_season_to_ongoing(db_path):
    """Season 1 in Ongoing, placements, every signup settled and its channels set, driver 1002
    placed in Pro and not yet committed. A manager presses ✅ Confirm placements on a review whose
    evidence reads Pro's rounds "as reviewed", in channel 610: the press asks
    the change queue once for the confirmation of season 1, carrying the review's evidence and the
    channel, which returns the season to Ongoing when it runs. Nothing is committed on the spot."""
    await _settle_every_signup(db_path)
    cog = _cog(db_path, SeasonStage.ONGOING_PLACEMENTS)
    interaction = _pressing()

    await _confirm(cog, interaction, fingerprint={"rounds of Pro": "as reviewed"})

    assert _asked(cog) == [{
        "season_id": 1, "season_number": 1,
        "fingerprint": {"rounds of Pro": "as reviewed"}, "channel_id": 610,
    }]
    assert await _uncommitted(db_path) == ["1002"]


async def test_confirming_refuses_while_a_signup_is_unsettled(db_path):
    """Racer (1003) signed up and is not yet placed. A manager presses ✅ Confirm placements:
    nothing is confirmed, and the refusal, seen by the manager alone, names Racer in code."""
    async with get_connection(db_path) as db:
        await db.execute("UPDATE driver_profiles SET current_state = 'UNASSIGNED' WHERE id = 3")
        await db.execute(
            "INSERT INTO signup_records (created_at, season_id, discord_user_id, "
            "server_display_name) VALUES ('2026-01-01T00:00:00+00:00', 1, '1003', 'Racer')"
        )
        await db.commit()
    cog = _cog(db_path, SeasonStage.ONGOING_PLACEMENTS)
    interaction = _pressing()

    await _confirm(cog, interaction)

    assert _asked(cog) == []
    assert await _uncommitted(db_path) == ["1002"]
    assert "Nothing has been confirmed" in acknowledgement(interaction)
    assert "Unsettled signup: **`Racer`** — not yet placed" in acknowledgement(interaction)


async def test_confirming_refuses_a_deleted_channel_and_commits_nothing(db_path):
    """The review stands five minutes, and a channel deleted from the server meanwhile
    changes nothing the fingerprint reads (#374)."""
    import discord

    await _settle_every_signup(db_path)
    cog = _cog(db_path, SeasonStage.ONGOING_PLACEMENTS)
    interaction = _pressing()
    interaction.guild.get_channel = MagicMock(
        side_effect=lambda cid: None if cid == 700 else MagicMock()
    )
    interaction.guild.fetch_channel = AsyncMock(
        side_effect=discord.NotFound(MagicMock(status=404), "Unknown Channel")
    )

    await _confirm(cog, interaction)

    refusal = acknowledgement(interaction)
    assert "**Pro**'s lineup channel is no longer on the server" in refusal
    assert "Nothing has been confirmed" in refusal
    assert _asked(cog) == []
    assert await _uncommitted(db_path) == ["1002"]


@pytest.mark.xfail(strict=True, reason="#1111: ✅ Confirm placements judges no division's role")
async def test_confirming_refuses_a_deleted_division_role_and_commits_nothing(db_path):
    """Every signup is settled and every channel is there, and Pro's role has been deleted from the
    server since the review. A manager presses ✅ Confirm placements: nothing is confirmed, and the
    refusal names Pro's role and `/division amend`, which replaces it [COR-CNF-054]."""
    await _settle_every_signup(db_path)
    cog = _cog(db_path, SeasonStage.ONGOING_PLACEMENTS)
    interaction = _pressing()
    interaction.guild = server_holding(roles_gone=(1,))

    await _confirm(cog, interaction)

    assert _asked(cog) == []
    assert acknowledgement(interaction) == (
        "⛔ Placements cannot be confirmed:\n"
        "- **Pro**'s role is no longer on the server — `/division amend`.\n"
        "**Nothing has been confirmed.**"
    )
    assert await _uncommitted(db_path) == ["1002"]


async def test_confirming_refuses_an_image_fault_and_commits_nothing(db_path):
    await _settle_every_signup(db_path)
    cog = _cog(db_path, SeasonStage.ONGOING_PLACEMENTS)
    cog.mid_season_configuration_faults = AsyncMock(
        return_value=["Inkscape is not installed on this host."]
    )
    interaction = _pressing()

    await _confirm(cog, interaction)

    refusal = acknowledgement(interaction)
    assert "Inkscape is not installed on this host." in refusal
    assert "Nothing has been confirmed" in refusal
    assert _asked(cog) == []
    assert await _uncommitted(db_path) == ["1002"]


async def test_confirming_names_every_fault_at_once(db_path):
    async with get_connection(db_path) as db:
        await db.execute("UPDATE driver_profiles SET current_state = 'UNASSIGNED' WHERE id = 3")
        await db.commit()
    cog = _cog(db_path, SeasonStage.ONGOING_PLACEMENTS)
    cog.mid_season_configuration_faults = AsyncMock(
        return_value=["Inkscape is not installed on this host."]
    )
    interaction = _pressing()

    await _confirm(cog, interaction)

    refusal = acknowledgement(interaction)
    assert "Unsettled signup: " in refusal
    assert "**Pro** has no lineup channel" in refusal
    assert "Inkscape is not installed on this host." in refusal
    assert _asked(cog) == []


async def test_confirming_a_season_no_longer_placing_confirms_nothing(db_path):
    cog = _cog(db_path, SeasonStage.ONGOING)
    interaction = _pressing()

    await _confirm(cog, interaction)

    assert "The season is no longer placing drivers." in acknowledgement(interaction)
    assert _asked(cog) == []
    assert await _uncommitted(db_path) == ["1002"]


async def test_cancelling_discards_the_uncommitted_placements_and_frees_their_seats(db_path):
    from leaguebot.core.stores import seat_store

    async with get_connection(db_path) as db:
        assert await seat_store.discard_uncommitted(db, 1) == 1
        await db.commit()

    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT COUNT(*) FROM team_seats WHERE driver_profile_id = 2"
        )
        assert (await cursor.fetchone())[0] == 0
    assert await _service(db_path).uncommitted_placements(1) == []


# ── The mid-season report ──────────────────────────────────────────────────────────
#
# The review is asked of the change queue (#439, slice 6b, C95; decision 5, "Whole review on
# the queue"). The command computes the report as it always did and asks `season.review.post`
# once, with the manager's interaction, to post it in the command's channel: the report's
# sections, each lineup picture the league will see in place of its text, and the question
# where it is offered. It builds no view and posts nothing public itself, so what a test reads
# as the public review is that request; the private reasons are still the command's
# follow-ups. A lineup that will not draw is found when the review's change draws it, and
# withholds the button there (`test_season_review_changes.py`).

POST = "season.review.post"
#: Today's drawing helpers of the mid-season review, stood down so the request is all a test
#: reads; they are gone once the review is asked of the queue.
_TODAY_S_DRAWING = (
    "_prerender_mid_season_lineups",
    "_post_review_lineup_image",
    "_discard_prepared_review_images",
)


def _report_cog(*, placements, unsettled=(), channels=(), roles=(), configuration=(),
                divisions=None, images=False):
    import leaguebot.core.cogs.season_cog as season_cog

    cog = _cog(":memory:", SeasonStage.ONGOING_PLACEMENTS)
    answer_switch(cog.bot.module_service, "images", images)
    cog.bot.change_queue.ask = AsyncMock(return_value=1)
    cog.bot.team_role_service.runs_reserves = AsyncMock(return_value=True)
    cog.bot.placement_service.uncommitted_placements = AsyncMock(return_value=placements)
    cog.bot.season_service.get_divisions = AsyncMock(
        return_value=divisions
        or [
            SimpleNamespace(id=DIVISION_ID, name="Pro", status="ACTIVE"),
            SimpleNamespace(id=99, name="Old", status="CANCELLED"),
        ]
    )
    cog.bot.team_service.get_division_teams = AsyncMock(
        return_value=[
            {"name": "Alpha", "full_name": "Alpha Racing", "seats": [{"discord_user_id": "1001"}, {"discord_user_id": "1002"}]},
            {"name": "Reserve", "full_name": "Reserve", "seats": [{"discord_user_id": None}]},
        ]
    )
    cog.placement_confirmation_faults = AsyncMock(
        return_value=placement_faults(unsettled=unsettled, channels=channels, roles=roles)
    )
    cog.mid_season_configuration_faults = AsyncMock(return_value=list(configuration))
    for name in _TODAY_S_DRAWING:
        if hasattr(SeasonCog, name):
            if name == "_discard_prepared_review_images":
                setattr(cog, name, MagicMock())
            elif name == "_post_review_lineup_image":
                setattr(cog, name, AsyncMock(return_value=getattr(season_cog, "REVIEW_IMAGE_TEXT", None)))
            else:
                setattr(cog, name, AsyncMock())
    return cog


def _placement(uid: str, *, division_id: int = DIVISION_ID, team="Alpha", test_name=None):
    return {
        "test_display_name": test_name, "discord_user_id": uid, "team_name": team,
        "team_full_name": f"{team} Racing" if team != "Reserve" else team,
        "division_id": division_id, "division_name": "Pro",
    }


async def _mid_season_report(cog, monkeypatch, interaction=None):
    """Run the command, returning what it shows as ``(text, ephemeral)``: the public review it
    asked the queue to post (its report's sections, then its question where it is offered),
    then its private follow-ups. It must ask `season.review.post` exactly once, with the
    manager's interaction, and post nothing public itself; the request is kept on the cog."""
    cog.views_made = record_review_views(monkeypatch)
    # The review's database is `:memory:`, which holds no season to fingerprint: the evidence the
    # report was computed from is given, as `test_season_review_report.py` gives it.
    from leaguebot.core.services.seasons import season_fingerprint_service as sfs

    async def _evidence(*_args, **_kwargs):
        return sfs.SeasonFingerprint({"the season": "as reported"})

    monkeypatch.setattr(sfs, "take_fingerprint", _evidence)
    interaction = interaction or _interaction()
    interaction.followup.send = AsyncMock(return_value=MagicMock())
    sent = interaction.followup.send
    with _gates_of(cog):
        await undecorate(SeasonCog.season_review)(cog, interaction)
    asked = [call for call in cog.bot.change_queue.ask.await_args_list
             if (call.kwargs.get("kind") or (call.args[0] if call.args else None)) == POST]
    assert len(asked) == 1, cog.bot.change_queue.ask.await_args_list
    [call] = asked
    assert call.kwargs.get("interaction") is interaction
    review = call.kwargs.get("payload") or call.args[1]
    cog.review_asked = review
    followups = [(str(c.args[0]) if c.args else "", bool(c.kwargs.get("ephemeral")))
                 for c in sent.await_args_list]
    assert [text for text, ephemeral in followups if not ephemeral] == [], (
        "the command posts nothing public itself"
    )
    public = [(text, False) for text in review["report"]]
    if review.get("question"):
        public.append((review["question"], False))
    return public + followups


def _offered(cog) -> bool:
    """Whether the review asked of the queue carries the question the button is offered on."""
    return bool(cog.review_asked.get("question"))


#: Two raced divisions, Pro and Am: Pro is the one the placements of these tests join.
_PRO_AND_AM = (
    SimpleNamespace(id=DIVISION_ID, name="Pro", status="ACTIVE"),
    SimpleNamespace(id=77, name="Am", status="ACTIVE"),
)


TITLE = "**Placements Review (Season #1) — mid-season**"


def _section_of(report: list[str], needle: str) -> int:
    """The index of the sole section of *report* holding *needle*."""
    (index,) = [i for i, section in enumerate(report) if needle in section]
    return index


def _lineup_wanted(cog, wanted: bool = True) -> None:
    """The league's lineup picture is switched on, or off, as answered by the drawing the builder
    attached to *cog*'s bot."""
    cog.bot.image_drawing.lineup_wanted = AsyncMock(return_value=wanted)


async def test_the_mid_season_review_names_each_driver_to_confirm_and_offers_the_button(monkeypatch):
    """Season 1 is placing two drivers mid-season, a member (1002) to Alpha Racing and the test
    driver Test Bravo to Reserve, both in Pro; Old is cancelled. The review asked of the queue,
    in the command's channel for season 1, names each driver and Pro's lineup as it will stand,
    says nothing of Old, and offers the question, open for the next 5 minutes, with the evidence
    its report was computed from; the command builds no view. It lists no module, since the
    mid-season review confirms no module choice. Its title is a section alone and first, the
    drivers to confirm come after Pro's lineup and close the report, and the question is last."""
    cog = _report_cog(
        placements=[
            _placement("1002"),
            _placement("9000", team="Reserve", test_name="Test Bravo"),
        ]
    )
    interaction = _interaction()

    messages = await _mid_season_report(cog, monkeypatch, interaction)
    text = "\n".join(m for m, _ in messages)

    assert "Placements Review (Season #1) — mid-season" in text
    assert "<@1002> → **Alpha Racing** in **Pro**" in text
    assert "Test Bravo → **Reserve** in **Pro**" in text
    assert "**Alpha Racing**: <@1001>, <@1002>" in text
    assert "**Reserve**: *(empty)*" in text
    assert "Old" not in text, "a cancelled division has no lineup to confirm"
    assert "**Modules**" not in text, "the mid-season review confirms no module choice"
    assert "Enabled" not in text and "Disabled" not in text
    assert "Do you confirm these placements?" in messages[-1][0]
    assert "for the next 5 minutes" in messages[-1][0]
    review = cog.review_asked
    report = review["report"]
    assert report[0].strip() == TITLE, "the title is a section of its own, first"
    assert _section_of(report, "**Pro** — lineup once confirmed") < _section_of(
        report, "Drivers to confirm"
    ) == len(report) - 1, "the drivers to confirm follow the lineups and close the report"
    assert (review["channel_id"], review["season_id"]) == (interaction.channel_id, 1)
    assert review["reviewer_id"] == 42
    assert review["evidence"]
    assert cog.views_made == []


async def test_the_mid_season_review_of_a_league_without_reserves_heads_no_reserve_team(
    monkeypatch,
):
    """The Reserve team has no role, so the league runs without reserves. Season 1 is placing one
    driver mid-season to Alpha Racing in Pro. The review's lineup of Pro names Alpha Racing and carries
    no Reserve heading."""
    cog = _report_cog(placements=[_placement("1002")])
    cog.bot.team_role_service.runs_reserves = AsyncMock(return_value=False)
    cog.bot.team_service.get_division_teams = AsyncMock(
        return_value=[
            {"name": "Alpha", "full_name": "Alpha Racing", "is_reserve": False, "seats": [{"discord_user_id": "1001"}]},
            {"name": "Reserve", "full_name": "Reserve", "is_reserve": True, "seats": [{"discord_user_id": None}]},
        ]
    )

    await _mid_season_report(cog, monkeypatch)

    text = "\n".join(cog.review_asked["report"])
    assert "**Alpha Racing**: <@1001>" in text
    assert "**Reserve**" not in text


async def test_a_mid_season_review_with_nothing_new_says_so(monkeypatch):
    """No driver is being placed: the report's last section, after Pro's lineup, says so."""
    cog = _report_cog(placements=[])

    await _mid_season_report(cog, monkeypatch)

    report = cog.review_asked["report"]
    assert report[-1].strip() == "*No new placement to confirm.*"
    assert _section_of(report, "**Pro** — lineup once confirmed") < len(report) - 1


async def test_an_unsettled_signup_withholds_the_mid_season_button(monkeypatch):
    """Racer's signup awaits approval and no driver is being placed: the review lists Racer under
    Unsettled signups as its last section, right after the summary that follows Pro's lineup, and
    withholds the question, telling the reviewer why in private."""
    cog = _report_cog(placements=[], unsettled=["**Racer** — awaiting approval"])

    messages = await _mid_season_report(cog, monkeypatch)

    refusal, ephemeral = messages[-1]
    assert ephemeral
    assert "Every signup must be settled" in refusal
    listing = [text for text, private in messages if not private and "Unsettled signups" in text]
    assert listing and "**Racer** — awaiting approval" in listing[0]
    report = cog.review_asked["report"]
    assert "Unsettled signups" in report[-1]
    assert report[-2].strip() == "*No new placement to confirm.*", "the summary comes before"
    assert _section_of(report, "**Pro** — lineup once confirmed") < len(report) - 2
    assert not _offered(cog)


# ── What else withholds the mid-season button (#374) ───────────────────────────────


def _private(messages) -> str:
    return "\n".join(text for text, private in messages if private)


async def test_a_deleted_channel_withholds_the_mid_season_button(monkeypatch):
    """Nothing clears a channel's id when Discord deletes it, and the confirmation posts each
    affected lineup: a lineup channel gone would take the post with it, the log alone told."""
    gone = "**Pro**'s lineup channel is no longer on the server — `/division lineup-channel`."
    cog = _report_cog(placements=[_placement("1002")], channels=[gone])

    messages = await _mid_season_report(cog, monkeypatch)

    assert "Every division needs every channel it posts to" in _private(messages)
    assert gone in _private(messages)
    assert not _offered(cog)


@pytest.mark.xfail(strict=True, reason="#1111: a review names no fault of a division's role")
async def test_a_deleted_division_role_withholds_the_mid_season_button(monkeypatch):
    """A driver waits to be confirmed in Pro, whose role has been deleted from the server. The
    mid-season review tells the reviewer privately, in one message of its own, with the command
    that replaces the role, and offers no button [COR-CNF-054, COR-REV-037]."""
    gone = "**Pro**'s role is no longer on the server — `/division amend`."
    cog = _report_cog(placements=[_placement("1002")], roles=[gone])

    messages = await _mid_season_report(cog, monkeypatch)

    assert [text for text, private in messages if private] == [
        "⛔ **Every division needs a role the bot can give its drivers.**\n"
        f"- {gone}\n"
        "Put each right, then run `/season placements-review` again."
    ]
    assert not _offered(cog)


async def test_the_channels_are_judged_upon_the_review_s_own_server(monkeypatch):
    cog = _report_cog(placements=[_placement("1002")])
    interaction = _interaction()
    interaction.followup.send = AsyncMock(return_value=MagicMock())

    with _gates_of(cog):
        await undecorate(SeasonCog.season_review)(cog, interaction)

    assert cog.placement_confirmation_faults.await_args.args == (
        cog.bot.db_path, 1, interaction.guild
    )


async def test_an_image_fault_withholds_the_mid_season_button(monkeypatch):
    """Templates, artwork and image settings may all change while a season is raced."""
    cog = _report_cog(
        placements=[_placement("1002")],
        configuration=["Template **Lineup**: the file is missing."],
    )

    messages = await _mid_season_report(cog, monkeypatch)

    assert "image module is not correctly configured" in _private(messages)
    assert "Template **Lineup**: the file is missing." in _private(messages)
    assert not _offered(cog)


async def test_every_fault_is_named_at_once(monkeypatch):
    cog = _report_cog(
        placements=[_placement("1002")],
        unsettled=["**Racer** — awaiting approval"],
        channels=["**Pro** has no lineup channel — `/division lineup-channel`."],
        configuration=["Inkscape is not installed on this host."],
    )

    private = _private(await _mid_season_report(cog, monkeypatch))

    assert "Every signup must be settled" in private
    assert "Every division needs every channel" in private
    assert "Inkscape is not installed" in private


async def test_every_division_s_lineup_is_drawn_in_its_place_where_lineups_are_pictures(
    monkeypatch,
):
    """Every division's lineup is shown alike, so where the league posts its lineups as pictures
    each one is drawn, not only that of a division a new driver joins. With the image module on
    and the lineup picture switched on, a driver placed in Pro and none in Am: the review asks two
    pictures, Pro's lineup then Am's, each drawn with its uncommitted drivers and carrying the
    lineup text it stands in for, and neither lineup is in the report as text. Each keeps its
    place: the report holds the division's heading, "📂 **<division>** — lineup once confirmed",
    as a section of its own, its picture follows it, and the picture's text does not repeat the
    heading. The title stands alone as the report's first section, and the drivers to confirm
    follow the last picture, as the report's last section. The question is offered."""
    cog = _report_cog(placements=[_placement("1002")], divisions=list(_PRO_AND_AM), images=True)
    _lineup_wanted(cog)

    await _mid_season_report(cog, monkeypatch)

    pictures = cog.review_asked["pictures"]
    assert [(p["kind"], p["division_id"]) for p in pictures] == [
        ("lineup", DIVISION_ID), ("lineup", 77)
    ]
    report = cog.review_asked["report"]
    pro, am = pictures
    for picture, name in ((pro, "Pro"), (am, "Am")):
        assert picture["include_uncommitted"] is True
        assert "**Alpha Racing**: <@1001>, <@1002>" in picture["text"]
        assert f"**{name}** — lineup once confirmed" not in picture["text"], (
            "the heading is not repeated"
        )
        assert report[picture["after_sections"] - 1] == (
            f"\U0001f4c2 **{name}** — lineup once confirmed"
        )
    assert pro["after_sections"] < am["after_sections"], "Pro's lineup comes before Am's"
    assert report[0] == TITLE, "the title stands alone, first"
    assert am["after_sections"] <= _section_of(report, "Drivers to confirm") == len(report) - 1, (
        "the drivers to confirm come after the last lineup, as the report's last section"
    )
    assert not any("**Alpha Racing**:" in section for section in report), "no lineup is shown as text"
    assert _offered(cog)


async def test_a_fake_driver_in_a_text_lineup_is_named_as_the_posted_lineup_names_it(monkeypatch):
    """Under test mode Pro's Alpha seats Kevin, a real member (1001), and Mock Alpha, a fake driver
    (9000000000000000001), whose account no member holds. The review's text lineup names each as
    the posted lineup does: the real member by mention, the fake driver by mention with its test
    name beside it, so that the manager can tell who it is."""
    cog = _report_cog(placements=[_placement("1002")])
    cog.bot.team_service.get_division_teams = AsyncMock(
        return_value=[
            {"name": "Alpha", "full_name": "Alpha Racing", "seats": [
                {"discord_user_id": "1001", "is_test_driver": False, "test_display_name": None},
                {"discord_user_id": "9000000000000000001", "is_test_driver": True,
                 "test_display_name": "Mock Alpha"},
            ]},
        ]
    )

    text = "\n".join(m for m, _ in await _mid_season_report(cog, monkeypatch))

    assert "**Alpha Racing**: <@1001>, <@9000000000000000001> (Mock Alpha)" in text


async def test_nothing_is_drawn_or_announced_where_the_lineup_graphic_is_off(monkeypatch):
    """With the image module on but the lineup picture switched off, a driver placed in Pro and
    none in Am: the review asks the queue for no picture, and both lineups, once confirmed, are
    in its report as text, Pro's then Am's."""
    cog = _report_cog(placements=[_placement("1002")], divisions=list(_PRO_AND_AM), images=True)
    _lineup_wanted(cog, wanted=False)

    await _mid_season_report(cog, monkeypatch)

    assert list(cog.review_asked.get("pictures") or []) == []
    report = cog.review_asked["report"]
    pro = _section_of(report, "\U0001f4c2 **Pro** — lineup once confirmed")
    am = _section_of(report, "\U0001f4c2 **Am** — lineup once confirmed")
    assert pro < am
    for index in (pro, am):
        assert "**Alpha Racing**: <@1001>, <@1002>" in report[index], "the lineup is shown as text"


async def test_only_the_image_checks_of_the_configuration_review_are_repeated(monkeypatch):
    """The season settled the rest (#374): its roles, its signup configuration and its team
    list are fixed, and its points were recorded upon it. A server points configuration
    removed or reordered mid-season must not stop drivers being placed."""
    cog = _cog(":memory:", SeasonStage.ONGOING_PLACEMENTS)
    answer_switch(cog.bot.module_service, "images", True)
    answer_switch(cog.bot.module_service, "results", True)
    answer_switch(cog.bot.module_service, "signup", True)
    cog.image_configuration_faults = AsyncMock(return_value=["Inkscape is not installed."])
    # Results' points gates, stood in where results keeps them (#283).
    from leaguebot.results.services.points import season_points_service

    missing = AsyncMock(return_value=["Standrad"])
    ordering = AsyncMock(return_value=["P2 beats P1"])
    monkeypatch.setattr(season_points_service, "missing_points_config_problems", missing,
                        raising=False)
    monkeypatch.setattr(season_points_service, "points_ordering_problems", ordering,
                        raising=False)
    cog.team_name_problems = AsyncMock(return_value=["a bad name"])

    assert await _mid_season_faults(cog) == ["Inkscape is not installed."]
    missing.assert_not_awaited()
    ordering.assert_not_awaited()


async def test_no_image_check_is_made_while_the_module_is_off():
    cog = _cog(":memory:", SeasonStage.ONGOING_PLACEMENTS)
    cog.image_configuration_faults = AsyncMock(return_value=["Inkscape is not installed."])

    assert await _mid_season_faults(cog) == []


# ── What the confirmation leaves ───────────────────────────────────────────────────


async def _settle_every_signup(db_path) -> None:
    """Every signup settled, and the division given the channels it posts to (#374), so the
    confirmation has nothing to refuse on."""
    async with get_connection(db_path) as db:
        await db.execute("UPDATE driver_profiles SET current_state = 'ASSIGNED'")
        await db.execute(
            "UPDATE divisions SET lineup_channel_id = 700, calendar_channel_id = 701"
        )
        await db.commit()


async def _placing(tmp_path, monkeypatch):
    """`placing_league`'s season 3 in Ongoing, placements: Marco in Pro and Conor in Am placed
    mid-season and not yet committed. Admin's ✅ Confirm placements is pressed on a mid-season
    review posted in channel 610; the queue is not run."""
    from tests.support.season_league import placing_league, post_mid_season_review, press_approve

    league = await placing_league(tmp_path, monkeypatch=monkeypatch)
    press = await press_approve(league, await post_mid_season_review(league))
    assert not league.errors, league.errors
    return league, press


async def test_a_lineup_discord_refuses_after_a_confirmation_stops_the_queue_and_the_placements_stand(
    tmp_path, monkeypatch,
):
    """On `placing_league`, Am's lineup channel refuses every post. Admin confirms the placements
    mid-season and the queue runs: it stops at the confirmation's own job posting Am's lineup, no
    separate lineup change asked, with Conor's placement committed and the season ongoing
    again. With the channel posting again, Retry posts Am's lineup once and the queue runs on."""
    import discord

    from leaguebot.core.services.drivers.lineup_posting import LINEUP_POST
    from tests.support.change_queue import change_rows, http_error, retry_job, run_queue, \
        stopped_job
    from tests.support.season_league import AM, CONOR, DIVISIONS, profile_id

    am_lineup = DIVISIONS[AM][3].lineup
    league, _press = await _placing(tmp_path, monkeypatch)
    league.channel(am_lineup).send_fails = http_error(discord.Forbidden, status=403)
    before = len(league.texts(am_lineup))

    await run_queue(league.bot)

    stopped = await stopped_job(league.db_path)
    assert stopped is not None and stopped["name"] == "post_lineup"
    changes = {row["id"]: row["kind"] for row in await change_rows(league.db_path)}
    assert changes[stopped["change_id"]] == KIND
    assert LINEUP_POST not in changes.values()
    [row] = await league.rows("SELECT committed FROM driver_season_assignments "
                              "WHERE driver_profile_id = ?", profile_id(CONOR))
    assert row["committed"] == 1
    assert (await league.season())["stage"] == "ONGOING"

    league.channel(am_lineup).send_fails = None
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert len(league.texts(am_lineup)) == before + 1


# ── The mid-season button (#439, slice 6b) ─────────────────────────────────────────
#
# The button reads its review from the review's row, not from its view's memory, and deletes
# and posts nothing itself: a review it ends is taken down by the queue (C92, C97, C97a). The
# confirmation asks the take-down once its own gates pass, ahead of its own work. The league
# and Alex's review standing in channel 700 (report R1 and R2, question Q) are
# `test_review_outcomes_recorded.py`'s.

#: The workflow of `season_review_workflows` the ✅ Confirm placements button hands a press on to.
CONFIRM = "confirm_mid_season_placements"


async def _standing_mid_season(tmp_path):
    """Alex's mid-season placements review of season 1, standing in channel 700."""
    from tests.core.test_review_outcomes_recorded import _standing

    return await _standing(tmp_path, "/season placements-review")


def _confirm_view(env, monkeypatch):
    """Alex's review's ✅ Confirm placements button, whose confirmation,
    `season_review_workflows.confirm_mid_season_placements`, is stood in, recorded and goes
    through. Returns the view and the stand-ins, the confirmation's under `CONFIRM`."""
    from tests.core.test_review_outcomes_recorded import _view_on

    return _view_on(env, "mid_season", CONFIRM, monkeypatch)


def _real_confirmation(env, monkeypatch, *, stage=SeasonStage.ONGOING_PLACEMENTS):
    """Alex's review's ✅ Confirm placements button, the view the builder's factory makes for the
    question, over the real confirmation, season 1 at *stage*, nothing unsettled and no fault: the
    gates it runs stood in on `approval_checks`."""
    from leaguebot.__main__ import _approve_view_for
    from leaguebot.core.services.seasons import approval_checks
    from tests.core.test_review_outcomes_recorded import REVIEWER

    env.bot.season_service.get_confirmed_season = AsyncMock(
        return_value=SimpleNamespace(id=1, season_number=1, stage=stage)
    )
    monkeypatch.setattr(approval_checks, "placement_confirmation_faults",
                        AsyncMock(return_value=placement_faults()))
    monkeypatch.setattr(approval_checks, "mid_season_configuration_faults",
                        AsyncMock(return_value=[]))
    return _approve_view_for(env.bot)({"view": "mid_season", "reviewer_id": REVIEWER})


def _press(env, user_id: int | None = None, name: str = "Alex"):
    from tests.core.test_review_outcomes_recorded import REVIEWER, _press_on

    return _press_on(env, REVIEWER if user_id is None else user_id, name)


async def _take_downs(env) -> list[dict]:
    from tests.core.test_review_outcomes_recorded import _take_downs as take_downs

    return await take_downs(env)


async def _prompt_rows(env) -> int:
    async with get_connection(env.db_path) as db:
        cursor = await db.execute("SELECT COUNT(*) FROM season_review_prompts")
        return (await cursor.fetchone())[0]


async def test_a_stumbled_confirmation_still_clears_its_review(tmp_path, monkeypatch):
    """On `placing_league`, Admin's mid-season review stands in channel 610, the season unchanged
    since its report. Admin presses ✅ Confirm placements and the queue runs, but the
    confirmation's save fails (a fault of the database). The review's take-down, asked ahead of
    the confirmation in the same request, stands and runs: the report and the question are
    deleted and the review's row forgotten, while the queue stops at the confirmation's save with
    nothing committed and the season still placing drivers."""
    from tests.core.test_mid_season_confirm_change import _failing_save
    from tests.support.change_queue import run_queue, stopped_job
    from tests.support.season_league import (
        REVIEW_CHANNEL, placing_league, post_mid_season_review, press_approve,
    )

    league = await placing_league(tmp_path, monkeypatch=monkeypatch)
    review = await post_mid_season_review(league)
    await press_approve(league, review)

    with _failing_save():
        await run_queue(league.bot)
        stopped = await stopped_job(league.db_path)
        assert stopped is not None and stopped["name"] == "apply"

    for message in [*review.report, review.prompt]:
        assert ("delete", REVIEW_CHANNEL, message.id) in league.events
    assert await league.rows("SELECT * FROM season_review_prompts") == []
    [row] = await league.rows(
        "SELECT COUNT(*) AS n FROM driver_season_assignments WHERE committed = 0"
    )
    assert row["n"] == 2
    assert (await league.season())["stage"] == "ONGOING_PLACEMENTS"


async def test_a_refused_confirmation_leaves_its_review_standing(tmp_path, monkeypatch):
    """The core specification's "Confirming placements", as for every review's button: a press
    refused at the press leaves the review and its button standing, to be pressed again within
    its five minutes. Alex's mid-season review stands, the season unchanged since its report, but
    the season is no longer placing drivers. Alex presses ✅ Confirm placements over the real
    confirmation: he is answered at once that the season is no longer placing drivers, no
    confirmation is asked of the queue, nothing is deleted, no take-down is asked, and the
    review's row stands."""
    from tests.core.test_review_outcomes_recorded import _season_since_the_review
    from tests.support.change_queue import change_rows

    env = await _standing_mid_season(tmp_path)
    await _season_since_the_review(env, monkeypatch)
    view = _real_confirmation(env, monkeypatch, stage=SeasonStage.ONGOING)
    interaction = _press(env)

    await type(view).approve(view, interaction, MagicMock())

    assert "no longer placing drivers" in acknowledgement(interaction)
    assert [row for row in await change_rows(env.db_path) if row["kind"] == KIND] == []
    assert env.channel.deleted == []
    assert await _take_downs(env) == []
    assert await _prompt_rows(env) == 1


async def test_the_reviewer_confirms_the_mid_season_placements(tmp_path, monkeypatch):
    """Alex's mid-season review stands, posted a moment ago, the season unchanged since its
    report, its row's evidence reading Pro's rounds "as reviewed". Alex, who ran it, presses
    ✅ Confirm placements: the confirmation is worked once, handed the press, the button's own
    name (which it records any refusal under) and the review's evidence, which the confirmation
    is judged against again when it runs. The button deletes nothing and asks no take-down
    itself: that is the confirmation's, asked of the queue with it."""
    from leaguebot.core.services.seasons.season_review_workflows import review_button
    from tests.core.test_review_outcomes_recorded import AREA, _season_since_the_review

    env = await _standing_mid_season(tmp_path)
    await _season_since_the_review(env, monkeypatch)
    view, workflows = _confirm_view(env, monkeypatch)
    interaction = _press(env)

    await type(view).approve(view, interaction, MagicMock())

    confirmation = getattr(workflows, CONFIRM)
    confirmation.assert_awaited_once()
    assert confirmation.await_args.args == (interaction,)
    asked = confirmation.await_args.kwargs
    assert asked["what"] == review_button("Confirm placements", "/season placements-review")
    assert asked["fingerprint"] == {AREA: "as reviewed"}
    assert env.channel.deleted == []
    assert await _take_downs(env) == []


async def test_mid_season_placements_changed_since_the_review_are_not_confirmed(
        tmp_path, monkeypatch):
    """Alex's mid-season review stands, its row recording Pro's rounds as its report described
    them; they have changed since. Alex presses ✅ Confirm placements a moment after the question
    appeared. He is refused privately, the reply naming Pro's rounds as changed and
    `/season placements-review` as the command to run again, and nothing is confirmed. The
    button deletes nothing itself: it asks the queue to take the review down, ending refused, as
    a review closed because the season has changed ends (core specification [COR-REV-060])."""
    from tests.core.test_review_outcomes_recorded import AREA, _season_since_the_review
    from tests.support.change_queue import acknowledgement

    env = await _standing_mid_season(tmp_path)
    await _season_since_the_review(env, monkeypatch, now="changed")
    view, workflows = _confirm_view(env, monkeypatch)
    interaction = _press(env)

    await type(view).approve(view, interaction, MagicMock())

    getattr(workflows, CONFIRM).assert_not_awaited()
    reply = acknowledgement(interaction)
    assert f"- {AREA}" in reply
    assert "`/season placements-review`" in reply
    assert env.channel.deleted == []
    [payload] = await _take_downs(env)
    assert (payload["ending"], payload["question_id"]) == ("refused", env.channel.q.id)


# ── What the log channel holds for the mid-season review (#482) ────────────────────
#
# The core specification's [COR-LOG-011]: a refusal is one line naming the
# member, what was refused and why, and a review that posts its question writes one line
# naming who ran it. A refusal by ✅ Confirm placements names the button and the review it
# belongs to, and one whose reply is a list carries every item of it.


def _manager_confirming(cog):
    """Manager (id 42) pressing ✅ Confirm placements, connected to the cog's log channel, the
    press not yet answered."""
    interaction = _pressing()
    interaction.client = cog.bot
    interaction.user.display_name = "Manager"
    return interaction


def _gone_by_now(cog):
    cog.bot.season_service.get_confirmed_season = AsyncMock(return_value=None)


def _moved_on(cog):
    cog.bot.season_service.get_confirmed_season = AsyncMock(
        return_value=SimpleNamespace(id=1, season_number=1, stage=SeasonStage.ONGOING)
    )


def _faults_on_every_count(cog):
    cog.placement_confirmation_faults = AsyncMock(
        return_value=placement_faults(
            unsettled=["**Racer** — awaiting approval"],
            channels=["**Pro** has no lineup channel set"],
        )
    )
    cog.mid_season_configuration_faults = AsyncMock(
        return_value=["Inkscape is not installed on this host."]
    )


@pytest.mark.parametrize(
    "arrange, reply_says, carried",
    [
        pytest.param(
            _gone_by_now, "The season is no longer placing drivers.",
            ["The season is no longer placing drivers. **Nothing has been confirmed.**"],
            id="no_season_being_raced",
        ),
        pytest.param(
            _moved_on, "The season is no longer placing drivers.",
            ["The season is no longer placing drivers. **Nothing has been confirmed.**"],
            id="the_season_no_longer_placing",
        ),
        pytest.param(
            _faults_on_every_count, "Placements cannot be confirmed:",
            [
                "Unsettled signup: **Racer** — awaiting approval",
                "**Pro** has no lineup channel set",
                "Inkscape is not installed on this host.",
            ],
            id="unsettled_signups_channel_and_image_faults",
        ),
    ],
)
async def test_every_mid_season_confirmation_refusal_is_recorded(
    db_path, arrange, reply_says, carried
):
    cog = _cog(db_path, SeasonStage.ONGOING_PLACEMENTS)
    arrange(cog)
    interaction = _manager_confirming(cog)

    await _confirm(cog, interaction)

    replies = "\n".join(
        call.args[0] for call in interaction.response.send_message.await_args_list
    )
    assert reply_says in replies
    assert "Nothing has been confirmed" in replies
    assert _asked(cog) == []
    assert await _uncommitted(db_path) == ["1002"]
    lines = [call.args[0] for call in cog.bot.output_router.post_log.await_args_list]
    assert len(lines) == 1, lines
    line = lines[0]
    head = line.splitlines()[0]
    assert head.startswith("⛔ ")
    assert "Confirm placements" in head and "/season placements-review" in head
    assert " refused for `Manager` (<@42>) — " in head
    for item in carried:
        assert item in line, (item, line)


async def test_a_posted_mid_season_review_writes_no_line_of_its_own_and_asks_the_review_as_the_manager_s(
        monkeypatch):
    """Manager (id 42) runs /season placements-review on a season being raced whose closed
    window left one driver to place, with nothing standing in the way. The command builds no
    view and writes no line naming `/season placements-review` itself: the review's change
    writes the line once its question is posted (#482, criterion 6;
    `test_season_review_changes.py`). It asks the review of the queue with Manager's
    interaction, the question offered."""
    cog = _report_cog(placements=[_placement("1002")])
    interaction = _interaction()
    interaction.client = cog.bot
    interaction.command.qualified_name = "season placements-review"
    interaction.user.display_name = "Manager"

    await _mid_season_report(cog, monkeypatch, interaction)

    assert cog.views_made == []
    logged = [str(call.args[0]) for call in cog.bot.output_router.post_log.await_args_list]
    assert [line for line in logged if "/season placements-review" in line] == []
    assert _offered(cog)
