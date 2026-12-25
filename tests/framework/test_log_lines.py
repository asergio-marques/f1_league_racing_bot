"""The standard lines a refusal, a cancel and a lapse write to the log channel (#442).

Every command, button and form that changes something, or tries to, records every outcome in the
log channel: a success, a refusal or a failure. `refuse` is the refusal's half. It answers the
member, seen by them alone, and writes one line in the standard form, naming the member by their
server display name and their mention. `record_abandoned` writes the line for a confirmation
cancelled or left to lapse. Neither ever raises: each runs where the command is already ending,
and a log channel that cannot be written must not cost the member their answer, nor the other
way about.

A reply too long for one Discord message is sent in parts, never cut off.
"""
from __future__ import annotations

import sqlite3
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

USER = 4242
SERVER = 5151


def _interaction(*, deferred: bool = False):
    """An interaction whose response knows whether it has been used, as Discord's does."""
    interaction = MagicMock()
    interaction.user.id = USER
    interaction.user.display_name = "Alex"
    state = {"done": deferred}

    async def _send_message(*_args, **_kwargs):
        state["done"] = True

    interaction.response.is_done = MagicMock(side_effect=lambda: state["done"])
    interaction.response.send_message = AsyncMock(side_effect=_send_message)
    interaction.followup.send = AsyncMock()
    interaction.client.output_router.post_log = AsyncMock()
    return interaction


def _sent(interaction) -> list[str]:
    calls = (
        interaction.response.send_message.await_args_list
        + interaction.followup.send.await_args_list
    )
    return [str(call.args[0]) for call in calls]


def _logged(interaction) -> list[str]:
    return [str(c.args[0]) for c in interaction.client.output_router.post_log.await_args_list]


def _http_error() -> discord.HTTPException:
    return discord.HTTPException(MagicMock(status=404, reason="Not Found"), "Unknown interaction")


@pytest.mark.parametrize(
    "case",
    [
        "answered", "deferred", "reason given", "reply fails", "post fails", "over long",
        "info mark", "hourglass mark",
        "chain mark", "pause mark",
    ],
)
async def test_refuse_replies_to_the_member_and_logs_one_line(case):
    from leaguebot.framework.utils.log_lines import refuse

    interaction = _interaction(deferred=case == "deferred")
    reply = "❌ Signups are already open.\nClose them with `/signup close` first."
    reason = None
    if case == "reason given":
        reason = "every line of the paste was refused"
    if case == "reply fails":
        interaction.response.send_message.side_effect = _http_error()
    if case == "post fails":
        interaction.client.output_router.post_log.side_effect = RuntimeError("database is locked")
    if case == "over long":
        reply = "\n".join(f"- Line {n}: position must be a positive integer" for n in range(90))
    if case == "info mark":
        reply = "ℹ️ Signups are already open.\nClose them with `/signup close` first."
    if case == "hourglass mark":
        reply = "⏳ Signups are already open.\nClose them with `/signup close` first."
    if case == "chain mark":
        reply = "⛓ Signups are already open.\nClose them with `/signup close` first."
    if case == "pause mark":
        reply = "⏸️ Signups are already open.\nClose them with `/signup close` first."

    await refuse(interaction, reply, what="`/signup open`", reason=reason)  # must not raise

    # The member is answered, seen by them alone, and on the route the interaction's state allows.
    if case == "deferred":
        interaction.response.send_message.assert_not_awaited()
        interaction.followup.send.assert_awaited()
    elif case != "over long":
        interaction.response.send_message.assert_awaited_once_with(reply, ephemeral=True)
    for call in (
        interaction.response.send_message.await_args_list
        + interaction.followup.send.await_args_list
    ):
        assert call.kwargs.get("ephemeral") is True
    if case == "over long":
        parts = _sent(interaction)
        assert len(parts) > 1, "an over-long reply was sent as one message"
        assert all(len(part) <= 2000 for part in parts)
        assert "\n".join(parts) == reply, "part of the reply was cut off"

    # One line in the log channel, in the standard form, even where the reply failed.
    if case == "post fails":
        return
    [line] = _logged(interaction)
    assert line.startswith(f"⛔ `/signup open` refused for `Alex` (<@{USER}>) — ")
    if case == "reason given":
        assert line.endswith(reason)
    elif case != "over long":
        assert "Signups are already open." in line
        assert "Close them with" not in line, "the reason defaults to the reply's first line"
    if case in ("info mark", "hourglass mark", "chain mark", "pause mark"):
        # A reply's own mark is the member's, not the line's: the line carries its own ⛔.
        assert line == f"⛔ `/signup open` refused for `Alex` (<@{USER}>) — Signups are already open."
        assert "ℹ" not in line and "⏳" not in line and "⛓" not in line and "⏸" not in line


def _bot(member_name: str | None = "Alex"):
    bot = MagicMock()
    bot.config_service.get_league_server_id = AsyncMock(return_value=SERVER)
    bot.league_settings = bot.config_service
    guild = MagicMock()
    if member_name is None:
        guild.get_member = MagicMock(return_value=None)
    else:
        member = MagicMock()
        member.display_name = member_name
        guild.get_member = MagicMock(return_value=member)
    bot.get_guild = MagicMock(return_value=guild)
    bot.output_router.post_log = AsyncMock()
    return bot


def _lines(bot) -> list[str]:
    return [str(c.args[0]) for c in bot.output_router.post_log.await_args_list]


@pytest.mark.parametrize(
    "case",
    ["cancelled", "lapsed", "member has left", "nobody recorded", "detail beneath", "post fails"],
)
async def test_record_abandoned_writes_each_standard_form_and_never_raises(case):
    from leaguebot.framework.utils.log_lines import record_abandoned

    bot = _bot(None if case == "member has left" else "Alex")
    if case == "post fails":
        bot.output_router.post_log.side_effect = RuntimeError("database is locked")
    member_id = None if case == "nobody recorded" else USER
    detail = "The round was put back as it was." if case == "detail beneath" else None

    await record_abandoned(  # must not raise
        bot,
        member_id,
        what="`/round amend` of round 3",
        lapsed=case == "lapsed",
        detail=detail,
    )

    if case == "post fails":
        bot.output_router.post_log.assert_awaited_once()
        return
    [line] = _lines(bot)
    head = line.splitlines()[0]
    if case == "cancelled":
        assert head == f"↩️ `/round amend` of round 3 cancelled by `Alex` (<@{USER}>)"
    elif case == "lapsed":
        assert head == (
            f"⌛ `/round amend` of round 3 lapsed unconfirmed (started by `Alex` (<@{USER}>))"
        )
    elif case == "member has left":
        assert head == f"↩️ `/round amend` of round 3 cancelled by <@{USER}>"
    elif case == "nobody recorded":
        assert head == "↩️ `/round amend` of round 3 cancelled by a member"
        assert "<@" not in line
    elif case == "detail beneath":
        assert head == f"↩️ `/round amend` of round 3 cancelled by `Alex` (<@{USER}>)"
        assert line.splitlines()[1].strip() == detail


@pytest.mark.parametrize(
    ("text", "bared"),
    [
        pytest.param("`<@5>` is out", "<@5> is out", id="a quoted mention"),
        pytest.param("``a`b`` and `<@5>`", "``a`b`` and <@5>", id="beside a two-backtick name"),
        pytest.param("a\\`b\\`\\`c and `<@5>`", "a\\`b\\`\\`c and <@5>", id="beside an escaped name"),
        pytest.param("`Alex` left `<@5>`", "`Alex` left <@5>", id="beside a name in code"),
        pytest.param(
            "1: `` is unknown\n2: `<@5>` is out\n3: `` is unknown",
            "1: `` is unknown\n2: <@5> is out\n3: `` is unknown",
            id="between empty quotes on other lines",
        ),
        pytest.param("`a<@5>b` (`<@5>`)", "`a<@5>b` (<@5>)", id="a name that holds a mention"),
    ],
)
def test_a_quoted_mention_is_left_bare_and_a_name_in_code_is_kept(text, bared):
    from leaguebot.framework.utils.log_lines import bare_mentions

    assert bare_mentions(text) == bared


def test_the_member_naming_helpers_import_from_member_names_and_log_lines_alike():
    """`interaction_errors` names the member too, and cannot import `log_lines` without a
    cycle, so the two helpers live in a leaf module of their own; `log_lines` keeps offering
    them to the callers that import them from it."""
    from leaguebot.framework.utils import log_lines, member_names

    assert log_lines.member_named is member_names.member_named
    assert log_lines.interaction_member is member_names.interaction_member


@pytest.mark.parametrize(
    "case",
    [
        "member object", "member id", "member has left", "nobody recorded", "post fails",
        "server look-up fails",
    ],
)
async def test_record_refusal_writes_the_standard_line_without_answering(case):
    """A typed wizard answer is refused by a public reply in the driver's channel, not by an
    interaction's, so `record_refusal` writes the refusal's line alone. It never raises. A member
    who cannot be looked up, the league's server unreadable, is named by mention alone."""
    from leaguebot.framework.utils.log_lines import record_refusal

    bot = _bot(None if case == "member has left" else "Alex")
    if case == "post fails":
        bot.output_router.post_log.side_effect = RuntimeError("database is locked")
    if case == "server look-up fails":
        bot.config_service.get_league_server_id.side_effect = sqlite3.OperationalError(
            "database is locked"
        )
    member: object
    if case == "member object":
        member = MagicMock(spec=discord.Member)
        member.id = USER
        member.display_name = "Alex"
    elif case == "nobody recorded":
        member = None
    else:
        member = USER

    await record_refusal(  # must not raise
        bot,
        member,
        what="the Availability step of Alex's signup wizard",
        reason="That time slot number is not in the list.",
    )

    if case == "post fails":
        bot.output_router.post_log.assert_awaited_once()
        return
    [line] = _lines(bot)
    named = {
        "member object": f"`Alex` (<@{USER}>)",
        "member id": f"`Alex` (<@{USER}>)",
        "member has left": f"<@{USER}>",
        "nobody recorded": "a member",
        "server look-up fails": f"<@{USER}>",
    }[case]
    assert line == (
        f"⛔ the Availability step of Alex's signup wizard refused for {named} — "
        "That time slot number is not in the list."
    )


async def test_refuse_forms_its_line_through_record_refusal(monkeypatch):
    """`refuse` writes its line through `record_refusal`, so the refusal's line is formed in one
    place; the line itself is unchanged (`test_refuse_replies_to_the_member_and_logs_one_line`)."""
    from leaguebot.framework.utils import log_lines

    seen: list[dict] = []

    async def _record(bot, member, *, what, reason):
        seen.append({"bot": bot, "what": what, "reason": reason})

    monkeypatch.setattr(log_lines, "record_refusal", _record)
    interaction = _interaction()

    await log_lines.refuse(interaction, "⛔ Signups are closed.", what="the “Sign Up” button")

    assert seen == [
        {"bot": interaction.client, "what": "the “Sign Up” button", "reason": "Signups are closed."}
    ]


@pytest.mark.parametrize(
    "reply,reasons",
    [
        pytest.param(
            "❌ The bot cannot post in <#111>.\n⛔ The bot cannot post in <#333>.",
            "The bot cannot post in <#111>.; The bot cannot post in <#333>.",
            id="two-lines",
        ),
        pytest.param(
            "⚠️ This server is already configured.", "This server is already configured.",
            id="one-line",
        ),
        pytest.param("", "", id="empty"),
    ],
)
def test_reply_reasons(reply, reasons):
    """A refusal naming more than one thing, one to a line (`/bot init`'s two unusable channels),
    is recorded whole: `reply_reasons` gives a two-line reply whose lines each open with a mark as
    both lines' reasons, each without its mark, joined by "; "; a one-line reply as its reason
    alone; and an empty reply as an empty string."""
    from leaguebot.framework.utils.log_lines import reply_reasons

    assert reply_reasons(reply) == reasons


# ── A picture's render notices (#635) ─────────────────────────────────────

#: A picture's notices as image hands them back: grouped by kind, repeats counted, no
#: line indented.
GROUPED = (
    "Font substituted ×25",
    "- Formula1 Display was unavailable, so a substitute was drawn (×25)",
    "Artwork not supplied by the league",
    "- `team_badge_1` — the directory's fallback was drawn for “Williams”",
)


def test_a_job_s_notice_line_opens_with_member_and_change_and_carries_the_grouped_body():
    from leaguebot.framework.utils.log_lines import drawn_notices_line

    line = drawn_notices_line("`Alex` (<@4242>)", "Season approval", "lineup — Pro", GROUPED)

    assert line == "\n".join(
        ["`Alex` (<@4242>) | Season approval | Image render notices — lineup — Pro:", *GROUPED]
    )


def test_a_job_opens_each_line_of_its_own_once_with_member_and_change():
    """A module job's lines mix the drawing's notice block with fault lines and a line already
    opened (the verdict's fallback line). Every line gains the opening of member and change, the
    one already opened keeps it once, and opening the result again changes nothing."""
    from leaguebot.framework.models.change import NoticeBlock
    from leaguebot.framework.utils.log_lines import job_notice_lines

    block = "\n".join(["Image render notices — drivers standings — Pro:", *GROUPED])
    opened = "`Alex` (<@4242>) | Results approval | ⚠️ Verdict image — posted as text"
    fault = "⚠️ Standings image — the template could not be read"

    lines = job_notice_lines(
        "`Alex` (<@4242>)", "Results approval", [fault, NoticeBlock(block), opened]
    )

    assert list(lines) == [
        f"`Alex` (<@4242>) | Results approval | {fault}",
        f"`Alex` (<@4242>) | Results approval | {block}",
        opened,
    ]
    assert job_notice_lines("`Alex` (<@4242>)", "Results approval", lines) == lines


def test_a_reply_s_image_notices_list_each_picture_s_grouped_notices_beneath_its_label():
    """Each picture is listed under its label, bolded whole: a label that holds bold of its own
    (the log line bolds the division in "check-in call of round 4 in Season 3 **Pro**") is
    flattened first, never left with stray asterisks. No line opens with a space: Discord reads one
    as nesting, and draws the bullets as a staircase and the next label inside the list above."""
    from leaguebot.framework.models.change import DrawnNotices
    from leaguebot.framework.utils.log_lines import drawn_notices_section

    section = drawn_notices_section([
        DrawnNotices(label="lineup — Pro", notices=GROUPED, link="https://log/1"),
        DrawnNotices(label="check-in call of round 4 in Season 3 **Pro**", notices=GROUPED,
                     link="https://log/2"),
    ]).splitlines()

    assert section == [
        "⚠️ **Image notices**",
        "**lineup — Pro** ([see them in the log](https://log/1))",
        *GROUPED,
        "**check-in call of round 4 in Season 3 Pro** ([see them in the log](https://log/2))",
        *GROUPED,
    ]
    assert not [line for line in section if line.startswith(" ")], section


# ── A confirmation closed by another member's command (#922) ──────────────

_ALEX, _SAM = "`Alex` (<@1>)", "`Sam` (<@2>)"


@pytest.mark.xfail(strict=True, reason="#922: no line records a confirmation that was replaced")
def test_a_replaced_confirmation_s_line_names_both_members():
    """Alex's `/round cancel` confirmation is replaced by a newer one Sam opened: one line names
    both, and beneath it says nothing was done from the older one."""
    from leaguebot.framework.utils.log_lines import replaced_line

    assert replaced_line(_ALEX, "`/round cancel`", by=_SAM) == (
        "↪️ `/round cancel` started by `Alex` (<@1>) was replaced by a newer one from "
        "`Sam` (<@2>)\n  Nothing was done from the older one."
    )


@pytest.mark.xfail(strict=True, reason="#922: no line records a confirmation closed by a command")
def test_a_confirmation_closed_by_another_command_s_line_names_both_members():
    """Alex's `/results amend review` panel is closed by Sam's `/results amend session`: one line
    names both members and both commands, with the detail given beneath it."""
    from leaguebot.framework.utils.log_lines import closed_line

    assert closed_line(
        _ALEX, "`/results amend review`", by=_SAM, because="`/results amend session`",
        detail="Nothing has been approved. Run /results amend review again.",
    ) == (
        "↪️ `/results amend review` started by `Alex` (<@1>) was closed by "
        "`/results amend session` from `Sam` (<@2>)\n"
        "  Nothing has been approved. Run /results amend review again."
    )
