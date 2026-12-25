"""A private panel offering one decision closes in place once it is answered (#750).

`OneShotView` is the base of every such panel. A press first claims it, and a second press is
refused; whatever the press decides, the panel's text is replaced by what became of it, with no
buttons left. Left unanswered, it closes with its lapse and records the lapse. Where Discord will
not edit it, the log channel says its buttons could not be removed (D2). Opening and ending are
noted on the change queue as the bot's bookkeeping, so that a confirmation open at a stop can be
recorded as lapsed at the next start (D3, D5, D6).

Each panel names the thing it decides (`about`), and a newer panel on the same thing closes the
older in place, whoever opened it (#922), so that none is left to lapse saying nothing was done of
something that was.

Constitution, as decided in #750: one-decision buttons are withdrawn once answered, cancelled or
timed out, and say in place what became of them; a press on a withdrawn button is refused with a
reply and recorded.

Every test here is `async def`: each constructs a `discord.ui.View`.
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from leaguebot.framework.models.change import ChangeOrigin
from leaguebot.framework.utils.log_lines import abandoned_line
from leaguebot.framework.utils.member_names import member_named
from tests.support.change_queue import http_error, member, member_interaction

WHAT = "`/thing do`"
#: What a confirm-or-keep panel says to do again.
AGAIN = "Run `/thing do` again"
DETAIL = (
    "Nothing was done from this confirmation. Run `/thing do` again if it is still needed."
)
DONE = "✅ Done."
ALREADY = "ℹ️ This confirmation has already been answered."
OPENER = member(4242, "Admin")
NAMED = member_named("Admin", 4242)
#: The thing the panels here decide, unless a test names another.
ABOUT = "thing.do:7"


def _panel(*, queue: Any = None, router: Any = None, defer_first: bool = False,
           about: str = ABOUT, opener: Any = OPENER) -> Any:
    """A panel on *about* opened by *opener*, of one button, Go, which claims the panel, defers
    first where asked, closes it with `DONE` and notes the press in `done`."""
    from leaguebot.framework.services.posting.one_shot_view import OneShotView

    class Panel(OneShotView):
        def __init__(self, **kwargs: Any) -> None:
            super().__init__(**kwargs)
            self.done: list[Any] = []

        @discord.ui.button(label="Go")
        async def go(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
            if not await self.claim(interaction):
                return
            if defer_first:
                await interaction.response.defer(ephemeral=True)
            await self.close(interaction, DONE)
            self.done.append(interaction)

    return Panel(
        change_queue=queue if queue is not None else _queue(),
        output_router=router if router is not None else _router(),
        member=opener,
        what=WHAT,
        lapse_detail=DETAIL,
        timeout=120,
        about=about,
    )


def _queue(order: list[str] | None = None, *, open_waits: asyncio.Event | None = None,
           fails: bool = False) -> Any:
    """A change queue recording what it is asked; the open's ask waits on *open_waits* where
    given, and every ask raises where *fails*."""
    queue = MagicMock()

    async def ask(kind: str, payload: dict[str, Any], **_kwargs: Any) -> int:
        if order is not None:
            order.append(f"{kind} asked")
        if kind == "confirmation.open" and open_waits is not None:
            await open_waits.wait()
        if fails:
            raise RuntimeError("the queue is broken")
        if order is not None:
            order.append(f"{kind} returned")
        return 1

    queue.ask = AsyncMock(side_effect=ask)
    return queue


def _router() -> Any:
    router = MagicMock()
    router.post_log = AsyncMock()
    return router


def _press(router: Any, *, user: Any = OPENER) -> Any:
    """A press of the panel by *user*, not yet answered, its bot carrying *router*."""
    return member_interaction(SimpleNamespace(output_router=router), user=user)


def _bound(view: Any) -> AsyncMock:
    """Bind *view* to an edit of the panel that records what it is given, and return the edit."""
    edit = AsyncMock()
    view.bind(edit)
    return edit


async def _settle() -> None:
    """Let the work the panel started in the background run to its end."""
    from leaguebot.framework.utils import background

    for _ in range(5):
        await asyncio.sleep(0)
        if background._running:
            await asyncio.gather(*list(background._running))


def _asks(queue: Any, kind: str) -> list[Any]:
    return [call for call in queue.ask.await_args_list if call.args[0] == kind]


def _closed_with(call: Any, text: str) -> bool:
    """Whether the edit *call* replaced the panel's text with *text* and took its buttons away."""
    return call.kwargs.get("content") == text and "view" in call.kwargs and (
        call.kwargs["view"] is None
    )


@pytest.mark.parametrize("deferred", [False, True], ids=["unanswered", "answered"])
async def test_a_press_closes_the_panel_with_its_text_and_no_buttons(deferred):
    """A press the panel's handler has not yet answered closes it through the press's own
    response; one it has answered (a deferral) closes it through the edit the panel was bound to.
    Either way the panel says what became of it, with no buttons, and the view stops."""
    router = _router()
    view = _panel(router=router, defer_first=deferred)
    edit = _bound(view)
    press = _press(router)

    await view.go.callback(press)
    await _settle()

    if deferred:
        assert not press.response.edit_message.await_args_list
        assert [_closed_with(call, DONE) for call in edit.await_args_list] == [True]
    else:
        assert [_closed_with(call, DONE) for call in press.response.edit_message.await_args_list
                ] == [True]
        assert not edit.await_args_list
    assert view.is_finished()
    assert view.done == [press]


async def test_a_second_press_is_refused_recorded_and_does_nothing():
    """A second press, arriving after the first has claimed the panel but before it has closed
    it, is told the confirmation has already been answered, seen by them alone; the refusal is
    recorded in the log channel; and the press does nothing."""
    router = _router()
    view = _panel(router=router)
    _bound(view)
    await _settle()
    first, second = _press(router), _press(router, user=member(4343, "Other"))

    assert await view.claim(first) is True
    await view.go.callback(second)

    assert second.response.send_message.await_args.args[0] == ALREADY
    assert second.response.send_message.await_args.kwargs.get("ephemeral") is True
    assert not second.response.edit_message.await_args_list
    assert view.done == []
    lines = [call.args[0] for call in router.post_log.await_args_list]
    assert len(lines) == 1
    assert lines[0].startswith(f"⛔ {WHAT} refused for {member_named('Other', 4343)}")


async def test_a_lapse_closes_the_panel_and_records_it_once():
    """Left unanswered until it times out, the panel is closed with its lapse, no buttons left,
    and the lapse is recorded once, naming the member who opened it, with the detail beneath."""
    router = _router()
    view = _panel(router=router)
    edit = _bound(view)

    await view.on_timeout()
    await _settle()

    assert len(edit.await_args_list) == 1
    closed = edit.await_args.kwargs
    assert closed["content"].startswith("⏱️ This confirmation lapsed.")
    assert DETAIL in closed["content"]
    assert "view" in closed and closed["view"] is None
    lines = [call.args[0] for call in router.post_log.await_args_list]
    assert lines == [abandoned_line(NAMED, WHAT, lapsed=True, detail=DETAIL)]


async def test_a_lapse_after_a_claim_does_nothing():
    """A panel a press has claimed is the press's to close: timing out after the claim neither
    edits the panel nor records a lapse."""
    router = _router()
    view = _panel(router=router)
    edit = _bound(view)
    assert await view.claim(_press(router)) is True

    await view.on_timeout()
    await _settle()

    assert not edit.await_args_list
    assert not router.post_log.await_args_list


@pytest.mark.parametrize("ending", ["unanswered", "answered", "lapse"])
async def test_an_edit_discord_refuses_is_recorded_and_the_outcome_stands(ending):
    """Discord refuses to edit the panel, through the press's response, through the bound edit
    after a deferral, or through the bound edit as the panel lapses: one line in the log channel,
    `buttons_not_removed_line`'s, names the member and the command and says the confirmation's
    buttons could not be removed and that a press of one is refused (D2). The outcome stands:
    a press is still carried out, a lapse is still recorded; the view stops and the confirmation
    is still noted as ended."""
    from leaguebot.framework.utils.log_lines import buttons_not_removed_line

    router = _router()
    queue = _queue()
    view = _panel(queue=queue, router=router, defer_first=ending == "answered")
    edit = _bound(view)
    edit.side_effect = http_error()
    if ending == "lapse":
        await view.on_timeout()
    else:
        press = _press(router)
        press.response.edit_message.side_effect = http_error()
        await view.go.callback(press)
    await _settle()

    line = buttons_not_removed_line(NAMED, WHAT)
    assert NAMED in line and WHAT in line
    assert "could not be removed" in line
    assert "a press of one is refused" in line
    logged = [call.args[0] for call in router.post_log.await_args_list]
    if ending == "lapse":
        assert sorted(logged) == sorted([
            line, abandoned_line(NAMED, WHAT, lapsed=True, detail=DETAIL)
        ])
        assert view.done == []
    else:
        assert logged == [line]
        assert view.done == [press]
    assert view.is_finished()
    assert len(_asks(queue, "confirmation.end")) == 1


async def test_binding_asks_for_the_confirmation_to_be_noted_open_as_the_bots_own():
    """Binding the panel asks the queue, in the background, to note the confirmation open: once,
    with no interaction, so no acknowledgement lands on the panel, and as the bot's own change.
    The note carries the member as the log channel names them, the command and the lapse detail."""
    queue = _queue()
    view = _panel(queue=queue)
    edit = _bound(view)
    await _settle()

    opened = _asks(queue, "confirmation.open")
    assert len(opened) == 1
    call = opened[0]
    assert call.kwargs.get("interaction") is None
    assert call.kwargs.get("origin") is ChangeOrigin.BOT
    payload = call.args[1]
    assert payload["token"]
    assert payload["member_named"] == NAMED
    assert payload["member_id"] == OPENER.id
    assert payload["what"] == WHAT
    assert payload["detail"] == DETAIL
    assert not edit.await_args_list
    assert not _asks(queue, "confirmation.end")


@pytest.mark.parametrize("ending", ["press", "lapse"])
async def test_each_ending_is_noted_once_after_the_open_and_after_the_press_is_answered(ending):
    """However the panel ends, the queue is asked once to note it ended, for the same token as
    the open: never before the open's ask has returned, even where the open is slow, and never
    before the panel has been closed, which answers the press."""
    order: list[str] = []
    slow_open = asyncio.Event()
    router = _router()
    queue = _queue(order, open_waits=slow_open)
    view = _panel(queue=queue, router=router)
    edit = AsyncMock(side_effect=lambda **_kw: order.append("panel closed"))
    view.bind(edit)
    await asyncio.sleep(0)

    if ending == "press":
        press = _press(router)
        press.response.edit_message.side_effect = lambda **_kw: order.append("panel closed")
        await view.go.callback(press)
    else:
        await view.on_timeout()
    for _ in range(5):
        await asyncio.sleep(0)
    slow_open.set()
    await _settle()

    ended = _asks(queue, "confirmation.end")
    assert len(ended) == 1
    assert ended[0].args[1]["token"] == _asks(queue, "confirmation.open")[0].args[1]["token"]
    assert ended[0].kwargs.get("interaction") is None
    assert order.index("confirmation.end asked") > order.index("confirmation.open returned")
    assert order.index("confirmation.end asked") > order.index("panel closed")


async def test_an_ask_that_fails_leaves_the_panel_working():
    """The queue raising on the open and on the end costs the panel nothing: a press still closes
    it with its text, and nothing raises to the press."""
    router = _router()
    view = _panel(queue=_queue(fails=True), router=router)
    _bound(view)
    await _settle()
    press = _press(router)

    await view.go.callback(press)
    await _settle()

    assert [_closed_with(call, DONE) for call in press.response.edit_message.await_args_list
            ] == [True]
    assert view.done == [press]
    assert view.is_finished()


# ---------------------------------------------------------------------------
# A newer panel on the same thing closes the older one (#922)
# ---------------------------------------------------------------------------

REPLACED = (
    "ℹ️ A newer confirmation has replaced this one. Nothing was done from this one."
)
NEWCOMER = member(4343, "Other")
NAMED_NEWCOMER = member_named("Other", 4343)
#: What the log channel records of Admin's panel replaced by Other's.
REPLACED_LINE = (
    f"↪️ {WHAT} started by {NAMED} was replaced by a newer one from {NAMED_NEWCOMER}"
    "\n  Nothing was done from the older one."
)


def _logged(router: Any) -> list[str]:
    return [call.args[0] for call in router.post_log.await_args_list]


async def test_a_newer_panel_on_the_same_thing_closes_the_older_whoever_opened_it():
    """Admin's panel is open on a thing and Other opens a second on the same thing. Admin's is
    closed where it stands, saying a newer confirmation has replaced it, with no buttons; its end
    is noted once, and the log channel gets one line naming both members, no lapse and no cancel.
    Other's stays live: its press closes it with its own outcome, and nothing more is logged."""
    router, queue = _router(), _queue()
    older = _panel(queue=queue, router=router)
    older_edit = _bound(older)
    await _settle()
    newer = _panel(queue=queue, router=router, opener=NEWCOMER)
    newer_edit = _bound(newer)
    await _settle()

    assert [_closed_with(call, REPLACED) for call in older_edit.await_args_list] == [True]
    assert older.is_finished()
    opened = _asks(queue, "confirmation.open")[0].args[1]["token"]
    assert [call.args[1]["token"] for call in _asks(queue, "confirmation.end")] == [opened]
    assert _logged(router) == [REPLACED_LINE]
    assert not newer.is_finished()
    assert not newer_edit.await_args_list

    press = _press(router, user=NEWCOMER)
    await newer.go.callback(press)
    await _settle()

    assert [_closed_with(call, DONE) for call in press.response.edit_message.await_args_list
            ] == [True]
    assert newer.done == [press]
    assert _logged(router) == [REPLACED_LINE]


@pytest.mark.parametrize("closed_first", [False, True], ids=["at_once", "once_closed"])
async def test_a_replaced_panel_can_neither_lapse_nor_be_pressed(closed_first):
    """A second panel opens on the same thing. From that moment, whether or not the first has been
    closed on Discord yet, the first's time running out records no lapse and changes nothing, and
    a press of it is told the confirmation has already been answered and does nothing."""
    router = _router()
    older = _panel(router=router)
    edit = _bound(older)
    await _settle()
    _bound(_panel(router=router, opener=NEWCOMER))
    if closed_first:
        await _settle()

    await older.on_timeout()
    late = _press(router)
    await older.go.callback(late)
    await _settle()

    assert late.response.send_message.await_args.args[0] == ALREADY
    assert older.done == []
    assert [_closed_with(call, REPLACED) for call in edit.await_args_list] == [True]
    assert not any("lapsed" in line for line in _logged(router))
    assert _logged(router).count(REPLACED_LINE) == 1


async def test_panels_on_different_things_stay_open_side_by_side():
    """Two panels of one command on different things are open at once: neither is closed and
    nothing is logged, and a press of each closes it with its own outcome."""
    router = _router()
    first, second = _panel(router=router), _panel(router=router, about="thing.do:8")
    edits = [_bound(first), _bound(second)]
    await _settle()

    assert not first.is_finished() and not second.is_finished()
    assert all(not edit.await_args_list for edit in edits)
    for view in (first, second):
        press = _press(router)
        await view.go.callback(press)
        assert view.done == [press]
        assert [_closed_with(call, DONE) for call in press.response.edit_message.await_args_list
                ] == [True]
        assert view.is_finished()
    await _settle()
    assert _logged(router) == []


async def test_a_panel_a_press_has_claimed_is_left_to_its_press():
    """Admin has pressed the panel, whose handler is still at work, when Other opens another on
    the same thing. Admin's is not replaced: it closes with its press's own text, and no line
    says it was replaced."""
    router = _router()
    older = _panel(router=router)
    edit = _bound(older)
    press = _press(router)
    assert await older.claim(press) is True

    _bound(_panel(router=router, opener=NEWCOMER))
    await _settle()
    assert not edit.await_args_list
    await older.close(press, DONE)
    await _settle()

    assert [_closed_with(call, DONE) for call in press.response.edit_message.await_args_list
            ] == [True]
    assert not edit.await_args_list
    assert _logged(router) == []


@pytest.mark.parametrize("ending", ["press", "lapse"])
async def test_a_panel_already_ended_keeps_the_text_it_ended_with(ending):
    """A panel answered, or left to lapse, is over. Its command run again on the same thing leaves
    it as it ended: it is not edited again and no line says it was replaced."""
    router = _router()
    older = _panel(router=router)
    edit = _bound(older)
    if ending == "press":
        await older.go.callback(_press(router))
    else:
        await older.on_timeout()
    await _settle()
    edits, lines = len(edit.await_args_list), _logged(router)

    _bound(_panel(router=router, opener=NEWCOMER))
    await _settle()

    assert len(edit.await_args_list) == edits
    assert _logged(router) == lines


async def test_an_older_panel_ending_leaves_the_newer_open_to_be_replaced():
    """A first panel is pressed and still at work when a second opens on the same thing; the
    first then ends. The second is still the one open: a third on the same thing closes it as
    replaced."""
    router = _router()
    first = _panel(router=router)
    _bound(first)
    press = _press(router)
    await first.claim(press)
    second = _panel(router=router)
    second_edit = _bound(second)
    await _settle()
    await first.close(press, DONE)
    await _settle()

    _bound(_panel(router=router, opener=NEWCOMER))
    await _settle()

    assert [_closed_with(call, REPLACED) for call in second_edit.await_args_list] == [True]
    assert _logged(router) == [REPLACED_LINE]


@pytest.mark.parametrize("refused", [True, False], ids=["discord_refuses", "a_fault"])
async def test_a_replacement_is_recorded_whatever_becomes_of_the_edit(refused):
    """The older panel cannot be edited as it is replaced. Where Discord refuses the edit, the line
    naming both members is written with the line saying the buttons could not be removed beside
    it; where the edit fails on a fault of any other kind, the line naming both members is
    written all the same."""
    from leaguebot.framework.utils.log_lines import buttons_not_removed_line

    router = _router()
    older = _panel(router=router)
    _bound(older).side_effect = http_error() if refused else RuntimeError("the edit is broken")
    _bound(_panel(router=router, opener=NEWCOMER))
    await _settle()

    beside = [buttons_not_removed_line(NAMED, WHAT)] if refused else []
    assert sorted(_logged(router)) == sorted([REPLACED_LINE, *beside])
    assert older.is_finished()


# `close_open`: a job closes the panel open on a thing it has just changed (#922)

STALE = "ℹ️ The thing changed after this was drawn, so it has closed."
STAGING = "`/thing stage`"
CLOSED_LINE = (
    f"↪️ {WHAT} started by {NAMED} was closed by {STAGING} from {NAMED_NEWCOMER}"
    "\n  Nothing was approved."
)


async def _close_open(about: str = ABOUT) -> list[str]:
    """Close what is open on *about* as Other's `/thing stage` would, and return its log lines."""
    from leaguebot.framework.services.posting.one_shot_view import close_open

    return list(await close_open(
        about, STALE, by=NAMED_NEWCOMER, because=STAGING, detail="Nothing was approved.",
    ))


@pytest.mark.parametrize("refused", [False, True], ids=["edited", "discord_refuses"])
async def test_closing_what_is_open_on_a_thing_hands_back_its_lines(refused):
    """Admin's panel is open on a thing that another member's command has changed. Closed for it,
    the panel reads the text given with no buttons, ends once, and lapses no more. The line naming
    both members, with the detail given beneath, is handed back rather than posted, the line that
    the buttons could not be removed with it where Discord refuses the edit."""
    from leaguebot.framework.utils.log_lines import buttons_not_removed_line

    router, queue = _router(), _queue()
    view = _panel(queue=queue, router=router)
    edit = _bound(view)
    if refused:
        edit.side_effect = http_error()
    await _settle()

    lines = await _close_open()
    await view.on_timeout()
    await _settle()

    beside = [buttons_not_removed_line(NAMED, WHAT)] if refused else []
    assert sorted(lines) == sorted([CLOSED_LINE, *beside])
    assert [_closed_with(call, STALE) for call in edit.await_args_list] == [True]
    assert view.is_finished()
    assert len(_asks(queue, "confirmation.end")) == 1
    assert _logged(router) == []


@pytest.mark.parametrize("fault", ["connection_reset", "server_disconnected"])
async def test_closing_hands_back_its_lines_where_the_connection_fails(fault):
    """Admin's panel is open on a thing and the connection fails as it is closed for another
    member's command. The line naming both members is still handed back, with the line saying the
    buttons could not be removed, and the panel is over, its end noted once."""
    import aiohttp

    from leaguebot.framework.utils.log_lines import buttons_not_removed_line

    router, queue = _router(), _queue()
    view = _panel(queue=queue, router=router)
    _bound(view).side_effect = (
        ConnectionResetError(104, "Connection reset by peer")
        if fault == "connection_reset"
        else aiohttp.ServerDisconnectedError()
    )
    await _settle()

    lines = await _close_open()
    await view.on_timeout()
    await _settle()

    assert sorted(lines) == sorted([CLOSED_LINE, buttons_not_removed_line(NAMED, WHAT)])
    assert view.is_finished()
    assert len(_asks(queue, "confirmation.end")) == 1
    assert _logged(router) == []


@pytest.mark.parametrize("standing", ["none", "another_thing", "pressed"])
async def test_closing_a_thing_with_no_panel_open_on_it_changes_nothing(standing):
    """Nothing is open on the thing: no panel at all, one on another thing, or one a press has
    already claimed. No line is handed back and the panel that stands is not touched."""
    router = _router()
    edit = AsyncMock()
    if standing != "none":
        view = _panel(router=router, about="thing.do:8" if standing == "another_thing" else ABOUT)
        view.bind(edit)
        if standing == "pressed":
            await view.claim(_press(router))
    await _settle()

    assert await _close_open() == []
    await _settle()
    assert not edit.await_args_list
    assert _logged(router) == []


# ---------------------------------------------------------------------------
# `AskOnConfirmView`: a panel whose one decision is to ask the queue one change (#830)
#
# Its closing words, and those of every confirm-or-keep panel, are the panel's own, composed from
# what to do again: nothing was done from this confirmation, and nothing of how things stand (#979).
# ---------------------------------------------------------------------------

QUESTION_KIND = "thing.do"
QUESTION_PAYLOAD = {"thing_id": 7}
ACT_LABEL = "🗑️ Do the thing"
KEPT = "↩️ Kept. Nothing was done from this confirmation."
LAPSED = (
    "⏱️ This confirmation lapsed. Nothing was done from it. "
    "Run `/thing do` again if it is still needed."
)
CONFIRMED = "✅ Confirmed. The outcome follows."
NOT_YOURS = "⛔ Not your action."


def _ask_on_confirm(*, queue: Any, router: Any, **style: Any) -> Any:
    """An `AskOnConfirmView` opened by admin 4242, asking `QUESTION_KIND` with `QUESTION_PAYLOAD`
    on the act's button and given `AGAIN` alone for its closing words; *style* is its
    `confirm_style`, where given."""
    from leaguebot.framework.services.posting.one_shot_view import AskOnConfirmView

    return AskOnConfirmView(
        change_queue=queue,
        output_router=router,
        member=OPENER,
        what=WHAT,
        question_kind=QUESTION_KIND,
        payload=QUESTION_PAYLOAD,
        confirm_label=ACT_LABEL,
        again=AGAIN,
        about=ABOUT,
        **style,
    )


def _confirm_or_keep(*, queue: Any, router: Any, **style: Any) -> Any:
    """A bare `ConfirmOrKeepView` opened by admin 4242, its act labelled `ACT_LABEL`, given
    `AGAIN` alone for its closing words; *style* is its `confirm_style`, where given. Its act is
    never pressed here."""
    from leaguebot.framework.services.posting.one_shot_view import ConfirmOrKeepView

    return ConfirmOrKeepView(
        change_queue=queue,
        output_router=router,
        member=OPENER,
        what=WHAT,
        confirm_label=ACT_LABEL,
        again=AGAIN,
        about=ABOUT,
        **style,
    )


@pytest.mark.xfail(
    strict=True, reason="#979: a confirm-or-keep panel does not yet compose its words from `again`"
)
@pytest.mark.parametrize("build", [_confirm_or_keep, _ask_on_confirm],
                         ids=["confirm_or_keep", "ask_on_confirm"])
@pytest.mark.parametrize(("style", "expected"), [
    ({}, discord.ButtonStyle.danger),
    ({"confirm_style": discord.ButtonStyle.success}, discord.ButtonStyle.success),
], ids=["default_red", "given_green"])
async def test_the_act_s_button_is_red_unless_its_style_says_otherwise(build, style, expected):
    """The act's button is red by default; an act that destroys nothing, as switching the daily
    driver-portrait updates on, is given green, and `AskOnConfirmView` hands the style on to
    `ConfirmOrKeepView`. "Keep it" is grey either way."""
    view = build(queue=_queue(), router=_router(), **style)

    assert view.confirm.style is expected
    assert view.cancel.style is discord.ButtonStyle.secondary


@pytest.mark.xfail(
    strict=True, reason="#979: a confirm-or-keep panel does not yet compose its words from `again`"
)
async def test_an_ask_on_confirm_press_asks_its_change_once_through_the_press():
    """The panel offers the act's button, labelled as it was given, beside "Keep it", and lapses
    after two minutes. The opener pressing the act closes the panel with "✅ Confirmed. The outcome
    follows." and asks the queue its change once, with its payload, through the press, so that the
    queue's acknowledgement and the outcome land on it; nothing is recorded in the log."""
    from leaguebot.framework.services.posting.one_shot_view import OneShotView

    queue, router = _queue(), _router()
    view = _ask_on_confirm(queue=queue, router=router)
    _bound(view)
    await _settle()
    press = _press(router)

    assert isinstance(view, OneShotView)
    assert view.confirm.label == ACT_LABEL
    assert view.cancel.label == "Keep it"
    assert view.timeout == 120

    await view.confirm.callback(press)
    await _settle()

    assert [_closed_with(call, CONFIRMED)
            for call in press.response.edit_message.await_args_list] == [True]
    asked = _asks(queue, QUESTION_KIND)
    assert len(asked) == 1
    assert asked[0].args[1] == QUESTION_PAYLOAD
    assert asked[0].kwargs.get("interaction") is press
    assert asked[0].kwargs.get("what") == WHAT
    assert view.is_finished()
    assert not router.post_log.await_args_list


@pytest.mark.xfail(
    strict=True, reason="#979: a confirm-or-keep panel does not yet compose its words from `again`"
)
@pytest.mark.parametrize("build", [_confirm_or_keep, _ask_on_confirm],
                         ids=["confirm_or_keep", "ask_on_confirm"])
async def test_an_ask_on_confirm_cancel_asks_nothing_and_records_the_cancel(build):
    """The opener pressing "Keep it", on a bare confirm-or-keep panel or on one that asks the queue
    its change, closes it saying nothing was done from this confirmation, asks the queue no change,
    and records the cancel in the log with the same words and what to run again beneath it."""
    queue, router = _queue(), _router()
    view = build(queue=queue, router=router)
    _bound(view)
    await _settle()
    press = _press(router)

    await view.cancel.callback(press)
    await _settle()

    assert [_closed_with(call, KEPT)
            for call in press.response.edit_message.await_args_list] == [True]
    assert not _asks(queue, QUESTION_KIND)
    assert [call.args[0] for call in router.post_log.await_args_list] == [
        abandoned_line(NAMED, WHAT, lapsed=False, detail=DETAIL)
    ]
    assert view.is_finished()


@pytest.mark.xfail(
    strict=True, reason="#979: a confirm-or-keep panel does not yet compose its words from `again`"
)
async def test_an_ask_on_confirm_press_by_another_member_is_refused_and_leaves_the_panel():
    """A member other than the opener pressing either button is told "⛔ Not your action.", seen
    by them alone, and the refusal is recorded; the panel stays open with its buttons and asks
    nothing, so that the opener's own press afterwards still asks the change once."""
    queue, router = _queue(), _router()
    view = _ask_on_confirm(queue=queue, router=router)
    _bound(view)
    await _settle()
    other = member(4343, "Other")
    acting, keeping = _press(router, user=other), _press(router, user=other)

    await view.confirm.callback(acting)
    await view.cancel.callback(keeping)

    for press in (acting, keeping):
        assert press.response.send_message.await_args.args[0] == NOT_YOURS
        assert press.response.send_message.await_args.kwargs.get("ephemeral") is True
        assert not press.response.edit_message.await_args_list
    assert not _asks(queue, QUESTION_KIND)
    assert not view.is_finished()
    lines = [call.args[0] for call in router.post_log.await_args_list]
    assert len(lines) == 2
    assert all(line.startswith(f"⛔ {WHAT} refused for {member_named('Other', 4343)}")
               for line in lines)

    owner = _press(router)
    await view.confirm.callback(owner)
    await _settle()
    assert len(_asks(queue, QUESTION_KIND)) == 1


@pytest.mark.xfail(
    strict=True, reason="#979: a confirm-or-keep panel does not yet compose its words from `again`"
)
@pytest.mark.parametrize("build", [_confirm_or_keep, _ask_on_confirm],
                         ids=["confirm_or_keep", "ask_on_confirm"])
async def test_a_confirm_or_keep_panel_left_unanswered_says_nothing_was_done_from_it(build):
    """Admin leaves a confirm-or-keep panel unanswered, a bare one or one that asks the queue its
    change. It closes, with no buttons, saying that nothing was done from it and what to run again
    if it is still needed. The lapse line in the log, and the note a restart would record the lapse
    from, carry the same words, and the queue is asked no change."""
    queue, router = _queue(), _router()
    view = build(queue=queue, router=router)
    edit = _bound(view)

    await view.on_timeout()
    await _settle()

    assert [_closed_with(call, LAPSED) for call in edit.await_args_list] == [True]
    assert _logged(router) == [abandoned_line(NAMED, WHAT, lapsed=True, detail=DETAIL)]
    assert [call.args[1]["detail"] for call in _asks(queue, "confirmation.open")] == [DETAIL]
    assert not _asks(queue, QUESTION_KIND)
