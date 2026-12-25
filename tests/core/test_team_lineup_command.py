"""`/team lineup`.

Issue #208. `tests/core/test_team_changes.py` covers the commands that change the team list, and
the Reserve team's role with them.

**`/team lineup` has two quite different outputs and the choice between them is a league
setting.** Where the image module's lineup graphic is enabled the command sends pictures; where
it is not, it writes the same information out as text. Both have to work, because a league
without the graphic is not a league without a lineup — and the textual path is the one that
gets forgotten, since the graphic is what anybody looks at while developing.

**The output is explicitly not the lineup of record** (FR-028). Nothing is written to
`lineup_message_id` and the lineup channel is untouched: this is a manager asking to see the
lineup, not the bot publishing it. A reader wiring this into the posting path would give a
league a second lineup post every time somebody ran the command.

**A rejected graphic refuses rather than falling back to text.** The caller is the one person
able to fix the template, so silently drawing text instead would hide a broken template from
the only person who could put it right (Constitution XIV.7). `test_a_rejected_graphic_refuses_
rather_than_falling_back` holds the reply, and `test_lineup_command.py` the rule itself and the
matching resource rule: every file already drawn in the batch is discarded when a later division
rejects, which is the one leak no posting path accounts for.

**The text path draws every seat, filled or empty.** An empty seat is information — it is where
a manager can place somebody — so it is listed as empty rather than omitted, and the seats are
enumerated from the team's capacity rather than from the rows that happen to exist.
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from leaguebot.core.cogs.team_cog import TeamCog
from tests.support.drawn_notices import told_section
from tests.support.lineup_drawing import LineupDrawingStub
from tests.support.undecorate import undecorate

SERVER_ID = 9208
SEASON_ID = 3
ACTOR_ID = 77


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


def _division(div_id: int, name: str, tier: int):
    return SimpleNamespace(id=div_id, name=name, tier=tier)


def _team(name: str, max_seats: int, seats: list[tuple[int, int | None, str | None]], *,
           full_name: str | None = None):
    return {
        "name": name,
        "full_name": full_name or name,
        "max_seats": max_seats,
        "is_reserve": name == "Reserve",
        "seats": [
            {"seat_number": n, "driver_profile_id": pid, "discord_user_id": uid}
            for n, pid, uid in seats
        ],
    }


def _make_cog(
    *,
    season=SimpleNamespace(id=SEASON_ID, season_number=1),
    divisions=None,
    teams=None,
    resolve=(11, "Division 1"),
    drawing: LineupDrawingStub | None = None,
    reserves: bool = True,
) -> TeamCog:
    """The cog over a bot whose drawing is *drawing*: by default one that does not draw the
    lineup, so the command takes its textual path. The Reserve team holds a role unless
    *reserves* is False, the league then running without reserves."""
    bot = MagicMock()
    bot.image_drawing = drawing if drawing is not None else LineupDrawingStub(wanted=False)
    bot.season_service = MagicMock()
    bot.season_service.get_confirmed_season = AsyncMock(return_value=season)
    bot.season_service.get_divisions = AsyncMock(
        return_value=divisions if divisions is not None else [_division(11, "Division 1", 1)]
    )
    bot.placement_service = MagicMock()
    bot.placement_service.resolve_division = AsyncMock(return_value=resolve)
    bot.team_service = MagicMock()
    bot.team_service.get_division_teams = AsyncMock(
        return_value=teams if teams is not None else []
    )
    bot.team_role_service = MagicMock()
    bot.team_role_service.runs_reserves = AsyncMock(return_value=reserves)
    bot.output_router = MagicMock()
    bot.output_router.post_log = AsyncMock(return_value=None)

    cog = TeamCog.__new__(TeamCog)
    cog.bot = bot
    return cog


def _interaction(members: dict | None = None, *, deletable: bool = True):
    """A command's interaction, whose replies Discord shows as it does, in `shown`.

    Each message the channel or the manager is shown is held as its text and whether it is seen
    by the manager alone. Discord gives the first follow-up after a deferral, or an edit of the
    deferred response, the deferral's visibility whatever the follow-up asks, so a public command
    whose first follow-up asks to be private is still seen in the channel; once the deferred
    response is deleted the next follow-up is seen as it asks. `deleted_after` counts the messages
    shown before the deferred response was deleted, and stays None until it is. Where the
    interaction is not *deletable*, Discord refuses the deletion."""
    interaction = MagicMock()
    interaction.guild_id = SERVER_ID
    interaction.user = MagicMock()
    interaction.user.id = ACTOR_ID
    interaction.user.display_name = "Manager"
    interaction.user.__str__ = lambda self: "Manager#0001"  # type: ignore[assignment]
    guild = MagicMock()
    guild.get_member = MagicMock(side_effect=lambda uid: (members or {}).get(int(uid)))
    interaction.guild = guild
    interaction.shown = []
    interaction.deleted_after = None
    deferred: dict[str, bool] = {}

    async def _defer(*, ephemeral: bool = False, **_) -> None:
        deferred["ephemeral"] = ephemeral
        deferred["awaiting"] = True

    def _visibility(asked: bool) -> bool:
        if deferred.pop("awaiting", False):
            return deferred["ephemeral"]
        return asked

    async def _send(content=None, *, ephemeral: bool = False, **_) -> None:
        interaction.shown.append((str(content), _visibility(ephemeral)))

    async def _edit(*, content=None, **_) -> None:
        if interaction.deleted_after is not None:
            raise discord.NotFound(MagicMock(status=404, reason="Not Found"), "Unknown Message")
        interaction.shown.append((str(content), _visibility(deferred.get("ephemeral", False))))

    async def _delete() -> None:
        if not deletable:
            raise discord.HTTPException(MagicMock(status=403, reason="Forbidden"), "Missing Access")
        deferred.pop("awaiting", None)
        interaction.deleted_after = len(interaction.shown)

    interaction.response = MagicMock()
    interaction.response.send_message = AsyncMock(side_effect=_send)
    interaction.response.defer = AsyncMock(side_effect=_defer)
    interaction.followup = MagicMock()
    interaction.followup.send = AsyncMock(side_effect=_send)
    interaction.edit_original_response = AsyncMock(side_effect=_edit)
    interaction.delete_original_response = AsyncMock(side_effect=_delete)
    return interaction


def _sent(interaction) -> str:
    return "\n".join(
        str(call.args[0])
        for call in interaction.followup.send.await_args_list
        + interaction.response.send_message.await_args_list
        if call.args
    )


async def _lineup(cog, interaction, *, division=None, public=False):
    await undecorate(TeamCog.team_lineup)(cog, interaction, division, public)


# ---------------------------------------------------------------------------
# The refusal ladder
# ---------------------------------------------------------------------------


async def test_no_active_season_is_refused(tmp_path):
    cog = _make_cog(season=None)
    interaction = _interaction()

    await _lineup(cog, interaction)

    assert "No season is being raced" in _sent(interaction)


async def test_an_unknown_division_is_refused_by_name(tmp_path):
    cog = _make_cog(resolve=None)
    interaction = _interaction()

    await _lineup(cog, interaction, division="Division 9")

    assert "Division 9" in _sent(interaction)
    assert "not found" in _sent(interaction)


async def test_a_season_with_no_divisions_says_so(tmp_path):
    cog = _make_cog(divisions=[])
    interaction = _interaction()

    await _lineup(cog, interaction)

    assert "No divisions found" in _sent(interaction)


# ---------------------------------------------------------------------------
# The textual path
# ---------------------------------------------------------------------------


async def test_every_division_is_listed_in_tier_order(tmp_path):
    """Tier order, not the order the query returned — a league reads its divisions from
    the top down."""
    cog = _make_cog(
        divisions=[_division(12, "Division 2", 2), _division(11, "Division 1", 1)]
    )
    interaction = _interaction()

    await _lineup(cog, interaction)

    sent = _sent(interaction)
    assert sent.index("Division 1") < sent.index("Division 2")


@pytest.mark.parametrize(
    "public, named",
    [
        pytest.param(
            False, "Seat 1: `_lewis_`", id="private",
        ),
        pytest.param(True, "Seat 1: _lewis_", id="public"),
    ],
)
async def test_a_seated_driver_is_named(tmp_path, public, named):
    """The driver whose server name is `_lewis_` holds Alpha's first seat. A manager asks for the
    lineup privately, and the name is given in code, as it is written; asked for publicly, where
    the league's members read it, the name is plain."""
    member = MagicMock()
    member.display_name = "_lewis_"
    cog = _make_cog(teams=[_team("Alpha", 2, [(1, 55, "4242"), (2, None, None)])])
    interaction = _interaction(members={4242: member})

    await _lineup(cog, interaction, public=public)

    assert named in _sent(interaction)


async def test_an_empty_seat_is_listed_as_empty(tmp_path):
    """An empty seat is where a manager can place somebody, so omitting it would hide the
    thing the command is most often run to find."""
    cog = _make_cog(teams=[_team("Alpha", 2, [(1, 55, "4242"), (2, None, None)])])
    interaction = _interaction()

    await _lineup(cog, interaction)

    sent = _sent(interaction)
    assert "Seat 1" in sent
    assert "Seat 2" in sent
    assert "(empty)" in sent


async def test_seats_are_enumerated_from_the_team_s_capacity(tmp_path):
    """A team of two whose seat rows are missing must still show two seats — the capacity
    is what the league configured, and the rows are only what happens to exist."""
    cog = _make_cog(teams=[_team("Alpha", 3, [])])
    interaction = _interaction()

    await _lineup(cog, interaction)

    sent = _sent(interaction)
    for seat in ("Seat 1", "Seat 2", "Seat 3"):
        assert seat in sent


async def test_a_driver_who_has_left_is_listed_by_id(tmp_path):
    cog = _make_cog(teams=[_team("Alpha", 1, [(1, 55, "4242")])])
    interaction = _interaction(members={})

    await _lineup(cog, interaction)

    assert "4242" in _sent(interaction)


async def test_a_division_with_no_teams_says_so(tmp_path):
    """Distinct from a division that does not exist, and a real state during setup."""
    cog = _make_cog(teams=[])
    interaction = _interaction()

    await _lineup(cog, interaction)

    assert "(no teams)" in _sent(interaction)


async def test_asking_publicly_sends_publicly(tmp_path):
    """The default is ephemeral; `public` is how a manager shows the division its lineup."""
    cog = _make_cog(teams=[_team("Alpha", 1, [(1, None, None)])])
    interaction = _interaction()

    await _lineup(cog, interaction, public=True)

    assert interaction.followup.send.await_args.kwargs["ephemeral"] is False


# ---------------------------------------------------------------------------
# The graphic path
# ---------------------------------------------------------------------------


_PROBLEM = "the lineup: `team_1` — Template is missing a field"


@pytest.mark.parametrize("before_it_drawn", [False, True], ids=["alone", "after_a_drawn_division"])
async def test_a_rejected_graphic_refuses_rather_than_falling_back(tmp_path, before_it_drawn):
    """The league draws its lineup, and a division's lineup cannot be drawn: the template is
    missing a field. The manager is told why, by that one message alone, and nothing else is
    sent, the text least of all: the caller is the one person able to fix the template, so
    drawing text instead would hide a broken template from the only person who could put it
    right. It is drawn as the command's output, never as the lineup of record. Where Division 1
    drew before Division 2 was refused, its picture is not sent with the refusal, nor after it,
    and is released."""
    png = tmp_path / "lineup.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n")
    if before_it_drawn:
        drawing = LineupDrawingStub(
            by_division={11: {"picture": png}, 12: {"problem": _PROBLEM}}
        )
        divisions = [_division(11, "Division 1", 1), _division(12, "Division 2", 2)]
        refused, drawn_for_command, discarded = "Division 2", [11, 12], [png]
    else:
        drawing = LineupDrawingStub(problem=_PROBLEM)
        divisions = [_division(11, "Division 1", 1)]
        refused, drawn_for_command, discarded = "Division 1", [11], []
    cog = _make_cog(
        divisions=divisions, teams=[_team("Alpha", 1, [(1, None, None)])], drawing=drawing
    )
    interaction = _interaction()

    await _lineup(cog, interaction)

    [call] = interaction.followup.send.await_args_list
    assert call.args[0] == (
        f"❌ {_PROBLEM}\n"
        f"_Lineup for **{refused}** was not drawn._"
    )
    assert call.kwargs["ephemeral"] is True
    assert "files" not in call.kwargs
    assert drawing.drawn_for_command == drawn_for_command
    assert drawing.drawn == []
    assert drawing.discarded == discarded


@pytest.mark.parametrize("public", [False, True], ids=["private", "public"])
async def test_a_drawn_lineup_is_sent_as_files(tmp_path, public):
    """The league draws its lineup, and Division 1's lineup is drawn, with no notice. The manager
    is sent the picture in place of the text, with no text above it, not even the division's name,
    which the picture carries (#929), seen by them alone unless they asked for it publicly, and
    nothing besides it; the picture is handed back to the drawing to release once sent, its file
    already closed, so that the release can remove it; and the command itself posts nothing to the
    log channel, the drawing being the one to report a picture's notices there."""
    png = tmp_path / "lineup.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n")
    drawing = LineupDrawingStub(picture=png)
    cog = _make_cog(teams=[_team("Alpha", 1, [(1, None, None)])], drawing=drawing)
    interaction = _interaction()
    closed_when_released = []
    release = drawing.discard_picture

    def _discard(path):
        sent = interaction.followup.send.await_args.kwargs["files"]
        closed_when_released.append(all(each.fp.closed for each in sent))
        release(path)

    drawing.discard_picture = _discard

    await _lineup(cog, interaction, public=public)

    [call] = interaction.followup.send.await_args_list
    assert call.args == () and "content" not in call.kwargs
    assert [each.filename for each in call.kwargs["files"]] == ["lineup.png"]
    assert call.kwargs["ephemeral"] is (not public)
    assert "Seat 1" not in _sent(interaction)
    assert drawing.discarded == [png]
    assert closed_when_released == [True]
    cog.bot.output_router.post_log.assert_not_awaited()


#: What the drawing noted of Division 1's lineup, and the link to the log channel's message it
#: reported the notice in.
_NOTICE = "a fallback flag stood in for Zara's"
#: That notice as the drawing hands it back: its kind's heading, then the notice naming its field.
_GROUPED = ("Artwork not supplied by the league", f"- `driver_flag_1` — {_NOTICE}")
_NOTICES_LINK = "https://discord.test/4242/7"


#: The one line the channel is shown where Discord refuses to delete the acknowledgement.
_NEUTRAL_LINE = "⛔ The lineup could not be shown."


@pytest.mark.parametrize(
    "asked",
    [
        "private",
        "public",
        "refused_after",
        "refused_after_public",
        "refused_after_public_undeletable",
        "unlinked",
    ],
)
async def test_a_drawn_lineup_s_notices_are_told_to_the_manager_alone_with_a_link(
    tmp_path, asked,
):
    """The league draws its lineup, and Division 1's lineup is drawn with a notice, a fallback
    flag standing in for Zara's, which the drawing reported to the log channel and hands back
    grouped under its kind's heading, naming its field. Asked for
    privately or publicly, the manager is sent the picture as asked, and the picture's post
    carries no text at all, so neither the notice nor a link; the manager is also sent, seen by them
    alone whatever `public` says, one follow-up listing the notice, grouped as it came, under "Image
    notices", labelled as the log line names the picture (`lineup — Division 1`) and linked to the
    log channel's message holding it
    (image spec, Lineup; Constitution XIV.4: no notice in a channel the drivers read). Where
    Division 2 is then refused (the template is missing a field), no picture is sent, and the
    manager is told the refusal and, seen by them alone, the notice already logged, linked. Asked
    for publicly, the channel is shown neither: the public acknowledgement is deleted before
    anything is sent, and the refusal and then the notice are each seen by the manager alone
    (Constitution XIV.4; image spec, Errors); where Discord refuses to delete the acknowledgement,
    the channel is shown one line naming no problem ("⛔ The lineup could not be shown.") and the
    manager is still told the refusal and the notice privately. Where
    the log channel would not take the notice, which costs the link and nothing else
    (Constitution XIV.4; image spec, Errors), the picture is still sent privately and the
    follow-up still lists the notice under its label, with no link."""
    png = tmp_path / "lineup.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n")
    linked = asked != "unlinked"
    division_1 = {"picture": png, "notices": _GROUPED}
    if linked:
        division_1["log_link"] = _NOTICES_LINK
    divisions = [_division(11, "Division 1", 1)]
    by_division = {11: division_1}
    refused = asked.startswith("refused_after")
    if refused:
        divisions.append(_division(12, "Division 2", 2))
        by_division[12] = {"problem": _PROBLEM}
    drawing = LineupDrawingStub(by_division=by_division)
    cog = _make_cog(
        divisions=divisions, teams=[_team("Alpha", 1, [(1, None, None)])], drawing=drawing
    )
    interaction = _interaction(deletable=not asked.endswith("undeletable"))

    await _lineup(cog, interaction, public="public" in asked)

    section = told_section("lineup — Division 1", _NOTICES_LINK if linked else None, _GROUPED)
    calls = interaction.followup.send.await_args_list

    def _content(call) -> str:
        return str(call.args[0] if call.args else call.kwargs.get("content", ""))

    told = [call for call in calls if section in _content(call)]
    assert len(told) == 1, calls
    assert told[0].kwargs["ephemeral"] is True
    assert "files" not in told[0].kwargs
    pictures = [call for call in calls if "files" in call.kwargs]
    if refused:
        assert pictures == [], calls
        assert any(f"❌ {_PROBLEM}" in _content(call) for call in calls), calls
        if "public" in asked:
            interaction.response.defer.assert_awaited_once_with(ephemeral=False)
            undeletable = asked.endswith("undeletable")
            channel = [text for text, alone in interaction.shown if not alone]
            assert channel == ([_NEUTRAL_LINE] if undeletable else []), interaction.shown
            if not undeletable:
                assert interaction.deleted_after == 0, interaction.shown
            private = [text for text, alone in interaction.shown if alone]
            assert private[0] == (
                f"❌ {_PROBLEM}\n_Lineup for **Division 2** was not drawn._"
            ), interaction.shown
            assert [text for text in private[1:] if section in text] == [section], (
                interaction.shown
            )
        return
    if not linked:
        assert not any("see them in the log" in _content(call) for call in calls), calls
    [picture] = pictures
    assert picture.args == () and "content" not in picture.kwargs
    assert picture.kwargs["ephemeral"] is (asked != "public")


@pytest.mark.parametrize("refused", [False, True], ids=["both_drawn", "division_2_refused"])
async def test_a_notices_section_over_the_message_limit_is_sent_in_parts(tmp_path, refused):
    """The league draws its lineup across two divisions, and each division's lineup is drawn with
    twelve long notices (a fallback flag standing in for a driver's own), grouped under their
    kind's heading as the drawing hands them back, each division's reported
    to the log channel in a message of its own, so that the notices section runs past the 2,000
    characters one Discord message holds. Asked for publicly, with both divisions drawn or with
    Division 2 then refused (the template is missing a field), the command does not fail: every
    follow-up carrying the section holds at most 1,990 characters and is seen by the manager
    alone, and together they carry every notice and both links to the log."""
    png = tmp_path / "lineup.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n")
    notices = {
        division: ("Artwork not supplied by the league ×12", *(
            f"- `driver_flag_{n}` — Division {division} notice {n}: a fallback flag stood in "
            f"for the driver's own, since the league's flag artwork names no country of that code"
            for n in range(1, 13)
        ))
        for division in (1, 2)
    }
    links = {division: f"https://discord.test/4242/{division}" for division in (1, 2)}
    division_2 = {"picture": None if refused else png, "notices": notices[2], "log_link": links[2]}
    if refused:
        division_2["problem"] = _PROBLEM
    drawing = LineupDrawingStub(by_division={
        11: {"picture": png, "notices": notices[1], "log_link": links[1]},
        12: division_2,
    })
    cog = _make_cog(
        divisions=[_division(11, "Division 1", 1), _division(12, "Division 2", 2)],
        teams=[_team("Alpha", 1, [(1, None, None)])],
        drawing=drawing,
    )
    interaction = _interaction()

    await _lineup(cog, interaction, public=True)

    calls = interaction.followup.send.await_args_list
    refusal = f"❌ {_PROBLEM}\n_Lineup for **Division 2** was not drawn._"
    parts = [
        call for call in calls
        if "files" not in call.kwargs and str(call.args[0]) != refusal
    ]
    told = "\n".join(str(call.args[0]) for call in parts)
    assert len(told) > 2000, told
    assert told.startswith("⚠️ **Image notices**")
    assert all(len(str(call.args[0])) <= 1990 for call in parts), calls
    assert all(call.kwargs["ephemeral"] is True for call in parts), calls
    for division in (1, 2):
        assert f"([see them in the log]({links[division]}))" in told
        for notice in notices[division][1:]:
            assert notice in told
    # The pictures' own message has no text to read.
    texts = [str(call.args[0]) for call in calls if "files" not in call.kwargs]
    assert [text for text in texts if text == refusal] == ([refusal] if refused else [])


async def test_the_drawing_is_handed_the_member_and_the_command(tmp_path):
    """The league draws its lineup, and Manager (member 77) runs `/team lineup` for Division 1.
    The drawing is handed, with the division, the member named as the log channel names them
    ("`Manager` (<@77>)") and the command (`/team lineup`), so that the log entry holding the
    picture's notices opens with both, as every other entry does (owner decision 2026-11-24;
    Constitution V)."""
    png = tmp_path / "lineup.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n")
    drawing = LineupDrawingStub(picture=png)
    cog = _make_cog(teams=[_team("Alpha", 1, [(1, None, None)])], drawing=drawing)
    interaction = _interaction()
    interaction.command = SimpleNamespace(qualified_name="team lineup")

    await _lineup(cog, interaction)

    assert drawing.drawn_for_command == [11]
    assert drawing.commanded == [("`Manager` (<@77>)", "`/team lineup`")]


async def test_a_drawing_that_fails_fails_the_command(tmp_path):
    """The league draws its lineup across two divisions: Division 1's is drawn, and drawing
    Division 2's raises (the database cannot be read). The error is not caught and worded by the
    command: it leaves the command, for the bot's failure reply and log line to report. Nothing is
    sent. That the picture already drawn is released is `test_lineup_command.py`'s."""
    png = tmp_path / "lineup.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n")
    drawing = LineupDrawingStub(
        by_division={11: {"picture": png}, 12: {"fault": RuntimeError("database is locked")}}
    )
    cog = _make_cog(
        divisions=[_division(11, "Division 1", 1), _division(12, "Division 2", 2)],
        teams=[_team("Alpha", 1, [(1, None, None)])],
        drawing=drawing,
    )
    interaction = _interaction()

    with pytest.raises(RuntimeError, match="database is locked"):
        await _lineup(cog, interaction)

    interaction.followup.send.assert_not_awaited()


@pytest.mark.parametrize(
    "refused",
    [
        "no_season",
        "unknown_division",
        "no_divisions",
        "drawing_fails",
        pytest.param("text_send_fails"),
    ],
)
async def test_a_public_lineup_refused_is_told_to_the_manager_alone(tmp_path, refused):
    """A manager asks for the lineup publicly, and it cannot be shown: no season is being raced;
    the division they named, Division 9, is not found; the season has no divisions; the league
    draws its lineup and drawing Division 1's raises (the database cannot be read); or the league
    does not draw its lineup and Discord refuses the first message of the text, which the bot
    answers, in those last two, with its standard failure reply. The public acknowledgement is
    deleted before anything is sent, and the manager alone is told why, by that one message; the
    channel is shown nothing (Constitution XIV.4: no problem in a channel the drivers read)."""
    from leaguebot.framework.utils.interaction_errors import describe, report_failure

    division = None
    if refused == "no_season":
        cog = _make_cog(season=None)
        told = "⛔ No season is being raced, so no lineup is confirmed."
    elif refused == "unknown_division":
        cog = _make_cog(resolve=None)
        division = "Division 9"
        told = "⛔ Division `Division 9` not found."
    elif refused == "no_divisions":
        cog = _make_cog(divisions=[])
        told = "No divisions found."
    elif refused == "drawing_fails":
        cog = _make_cog(
            teams=[_team("Alpha", 1, [(1, None, None)])],
            drawing=LineupDrawingStub(fault=RuntimeError("database is locked")),
        )
        told = None
    else:
        cog = _make_cog(teams=[_team("Alpha", 1, [(1, None, None)])])
        told = None
    interaction = _interaction()
    interaction.command = SimpleNamespace(qualified_name="team lineup")
    interaction.client = SimpleNamespace(output_router=None)
    if refused == "text_send_fails":
        # Discord refuses the text's first message, which is then never shown.
        send = interaction.followup.send.side_effect

        async def _refuse_the_text(content=None, **kwargs) -> None:
            if str(content).startswith("**Division 1**"):
                raise discord.HTTPException(
                    MagicMock(status=500, reason="Internal Server Error"), "Discord is down"
                )
            await send(content, **kwargs)

        interaction.followup.send.side_effect = _refuse_the_text

    try:
        await _lineup(cog, interaction, division=division, public=True)
    except (RuntimeError, discord.HTTPException) as error:
        # As the command tree answers a command that fails.
        await report_failure(interaction, error, what=describe(interaction))

    interaction.response.defer.assert_awaited_once_with(ephemeral=False)
    assert interaction.deleted_after == 0, interaction.shown
    [(text, alone)] = interaction.shown
    assert alone is True
    if told is None:
        assert text.startswith("❌ `/team lineup` stopped on a fault in the bot"), text
    else:
        assert text == told


async def test_a_later_message_refused_leaves_the_pictures_already_shown(tmp_path):
    """A season of eleven divisions, each drawn, is asked for publicly, and Discord refuses the
    second message, the eleventh division's (#962). The first ten pictures stay in the channel:
    they are what the public acknowledgement became, so it is not deleted. The manager alone is
    told of the fault, and every picture is handed back to be released, its file closed."""
    from leaguebot.framework.utils.interaction_errors import describe, report_failure

    tiers = range(1, 12)
    pngs = {tier: tmp_path / f"lineup_{tier}.png" for tier in tiers}
    for png in pngs.values():
        png.write_bytes(b"\x89PNG\r\n\x1a\n")
    drawing = LineupDrawingStub(by_division={tier: {"picture": pngs[tier]} for tier in tiers})
    cog = _make_cog(
        divisions=[_division(tier, f"Division {tier}", tier) for tier in tiers], drawing=drawing
    )
    interaction = _interaction()
    interaction.command = SimpleNamespace(qualified_name="team lineup")
    interaction.client = SimpleNamespace(output_router=None)
    send = interaction.followup.send.side_effect
    handed = []

    async def _refuse_the_second(content=None, **kwargs) -> None:
        handed.extend(kwargs.get("files", []))
        if len(kwargs.get("files", [])) == 1:
            raise discord.HTTPException(
                MagicMock(status=500, reason="Internal Server Error"), "Discord is down"
            )
        await send(content, **kwargs)

    interaction.followup.send.side_effect = _refuse_the_second

    with pytest.raises(discord.HTTPException) as refused:
        await _lineup(cog, interaction, public=True)
    # As the command tree answers a command that fails.
    await report_failure(interaction, refused.value, what=describe(interaction))

    assert interaction.deleted_after is None, interaction.shown
    [(_pictures, first_alone), (told, told_alone)] = interaction.shown
    assert first_alone is False
    assert told.startswith("❌ `/team lineup` stopped on a fault in the bot"), told
    assert told_alone is True
    assert len(handed) == 11 and all(each.fp.closed for each in handed)
    assert drawing.discarded == list(pngs.values())


async def test_the_lineup_names_each_team_by_its_full_name():
    """A team is shown by its full name and typed by its shorthand (#381)."""
    cog = _make_cog(
        teams=[_team("RBR", 2, [(1, 7, "900"), (2, None, None)], full_name="Oracle Red Bull Racing")]
    )
    interaction = _interaction()

    await _lineup(cog, interaction)

    assert "Oracle Red Bull Racing" in _sent(interaction)


async def test_a_reserve_team_with_no_role_has_no_heading():
    """The league does not draw its lineup, and its Reserve team has no role, so it runs without
    reserves. Division 1 has Alpha and an empty Reserve team: the text lists Alpha and never names
    Reserve."""
    cog = _make_cog(
        teams=[_team("Alpha", 1, [(1, None, None)]), _team("Reserve", -1, [])], reserves=False
    )
    interaction = _interaction()

    await _lineup(cog, interaction)

    assert "Alpha" in _sent(interaction)
    assert "Reserve" not in _sent(interaction)


async def test_every_seated_reserve_is_listed_under_the_reserve_heading():
    """The league does not draw its lineup, and its Reserve team has a role. Division 1's Reserve
    team, whose seats have no limit (stored as -1), seats Lewis in seat 1 and Max in seat 3, seat 2
    standing empty since a driver left it: the text names both under the Reserve heading."""
    lewis, max_ = MagicMock(display_name="Lewis"), MagicMock(display_name="Max")
    cog = _make_cog(teams=[
        _team("Alpha", 1, [(1, None, None)]),
        _team("Reserve", -1, [(1, 55, "4242"), (2, None, None), (3, 56, "4343")]),
    ])
    interaction = _interaction(members={4242: lewis, 4343: max_})

    await _lineup(cog, interaction)

    under = _sent(interaction).split("**Reserve**")[1]
    assert "Lewis" in under and "Max" in under
