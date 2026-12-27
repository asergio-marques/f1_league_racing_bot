"""The base of every private panel that offers one decision: it closes in place once answered.

A manager's confirmation (`/round amend`, the results disable, a restore, the backup question)
is answered once, and then it is over. `OneShotView` makes that visible: whatever ends the panel,
a press of one of its buttons or the lapse of its time, its text is replaced by what became of it
with no buttons left, so that nothing offers a decision that is no longer open.

**One panel is open on one thing.** Each panel names what it decides (`about`): the act and its
target, never the member, so that a newer panel on the same thing replaces the older whoever
opened it. A panel left beside one that has been answered would lapse later and record that
nothing was done of something that was. `_OPEN` holds the panel open on each thing, in memory
alone, since a restart ends every private panel already; a pack and a factory reset forget it
(`forget_open_panels`). As a newer panel is bound, it claims the older at once, before anything is
awaited, so that no press or lapse of the older can win after; the older then closes by its own
edit, saying it has been replaced (`REPLACED`), and one line naming both members records it
(`_record_replaced`), with no lapse and no cancel. That close runs in the context the older panel
was bound in, so that a log channel that cannot take the line warns the member whose panel it
was, not the one whose command replaced it. A panel a press has claimed is left to its press.

**A change that alters what a panel was drawn from closes it** with `close_open`, which hands its
log lines back rather than posting them, since it is called inside a job.

**A press claims the panel first** (`claim`). A second press, arriving before the first has closed
the panel, is refused with a reply and recorded, and does nothing: two members cannot both decide.
A lapse after a claim does nothing either; the press owns the panel's ending.

**The panel is closed through the response where the press is not yet answered, and through the
edit it was bound to otherwise** (`bind`): a press the handler has deferred can no longer edit the
message through its response. The edit is discord.py's `edit_original_response` of the command, or
the `edit` of a followup posted with `wait=True`.

**The view is handed what it uses** and looks nothing up on the bot: the change queue, the output
router, the member who opened it, the command as the log line names it (`what`) and the detail of
its lapse, and optionally the text the panel says on a lapse where "This confirmation lapsed." does
not fit it. A confirm-or-keep panel is handed only what to do again, and composes those words
itself (`ConfirmOrKeepView`). A panel that no command opened is `named_as_panel`: its `what` is its
name, and the queue's notes call it that, not "<name>'s confirmation". `on_error` is the base's.

**Binding notes the confirmation open, and every ending notes it ended** (`confirmation.open`,
`confirmation.end`; `open_confirmations.py`), so that one left open at a stop is recorded as lapsed
at the next start. Both are asked in the background, as the bot's own change and with no
interaction, so that no acknowledgement lands on the panel; an ask that fails costs the panel
nothing. The end is asked only after the open's ask has returned, and only after the panel has been
closed, which answers the press: a note never delays the answer, and never overtakes its open. A
panel whose act leaves nothing to note an end in, as a pack leaves the queue and the confirmations
it had, ends with `end(note=False)` and asks none.

**A panel whose buttons are the act's and "Keep it" is a `ConfirmOrKeepView`; where the press asks
the queue one change it is an `AskOnConfirmView`.** They hold the pair every such panel would
otherwise write by hand (check who pressed, claim, close, ask the queue, record the cancel), so that
a fix to the pair is made once. A panel offering any other pair, a Confirm and a Cancel, keeps its
own as a `OneShotView`.
"""

from __future__ import annotations

import asyncio
import contextvars
import logging
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

import aiohttp
import discord

from leaguebot.framework.models.change import ChangeOrigin
from leaguebot.framework.services.posting.open_confirmations import END, OPEN, open_key
from leaguebot.framework.services.posting.output_router import OutputRouter
from leaguebot.framework.services.queue.change_queue import ChangeQueue
from leaguebot.framework.utils.background import start_background
from leaguebot.framework.utils.interaction_errors import report_failure
from leaguebot.framework.utils.league_bot import bot_of
from leaguebot.framework.utils.league_server import LeagueView
from leaguebot.framework.utils.log_lines import (
    abandoned_line,
    buttons_not_removed_line,
    closed_line,
    record_abandoned,
    refuse,
    replaced_line,
)
from leaguebot.framework.utils.member_names import member_named

log = logging.getLogger(__name__)

ALREADY_ANSWERED = "ℹ️ This confirmation has already been answered."
NOT_YOUR_ACTION = "⛔ Not your action."
CONFIRMED = "✅ Confirmed. The outcome follows."
REPLACED = "ℹ️ A newer confirmation has replaced this one. Nothing was done from this one."
#: What a confirm-or-keep panel reads once "Keep it" is pressed.
KEPT = "↩️ Kept. Nothing was done from this confirmation."

#: Replaces the panel's text and takes its buttons away, as `discord.Message.edit` takes them.
PanelEdit = Callable[..., Awaitable[object]]

#: The panel open on each thing, by what it is about.
_OPEN: dict[str, OneShotView] = {}


def forget_open_panels() -> None:
    """Forget which panel is open on each thing, closing none: the league they belong to is
    gone."""
    _OPEN.clear()


async def close_open(
    about: str, text: str, *, by: str, because: str, detail: str
) -> tuple[str, ...]:
    """Close the unclaimed panel open on *about* with *text*, and return its log lines.

    For a job that has changed what the panel was drawn from: a job never posts to the log
    channel itself, so the lines are returned for its result. *by* names the member whose
    command changed it, *because* that command, and *detail* goes beneath the line
    (`closed_line`); `buttons_not_removed_line` follows where Discord refuses the edit or the
    connection to it fails, so that a panel closed here is never left unrecorded. Returns none
    where no panel is open on *about*, or a press has claimed it.
    """
    view = _OPEN.get(about)
    if view is None or view._claimed:
        return ()
    return await view._close_for(text, by=by, because=because, detail=detail)


class OneShotView(LeagueView):
    """A private panel offering one decision, closed in place by whatever ends it.

    A subclass keeps what it needs under names of its own, and never sets over an attribute set
    here. It may read them, and may replace the hooks that record how the panel ended
    (`_record_lapse`, `_record_replaced`)."""

    def __init__(
        self,
        *,
        change_queue: ChangeQueue,
        output_router: OutputRouter,
        member: discord.abc.User,
        what: str,
        about: str,
        lapse_detail: str,
        lapse_text: str | None = None,
        named_as_panel: bool = False,
        timeout: float = 120,
    ) -> None:
        super().__init__(timeout=timeout)
        self._about = about
        self._opened_in: contextvars.Context | None = None
        self._change_queue = change_queue
        self._output_router = output_router
        self._member = member
        self._named = member_named(getattr(member, "display_name", None), member.id)
        self._what = what
        self._lapse_detail = lapse_detail
        self._lapse_text = lapse_text or f"⏱️ This confirmation lapsed. {lapse_detail}"
        # A panel a command opened is noted as "<command>'s confirmation"; one no command opened
        # is noted as it is named, so that a stop notice never reads "…'s confirmation's confirmation".
        self._note_name = what if named_as_panel else f"{what}'s confirmation"
        self._token = uuid.uuid4().hex
        self._edit: PanelEdit | None = None
        self._claimed = False
        self._open_noted: asyncio.Task[None] | None = None
        self._end_noted = False

    @property
    def open_key(self) -> str:
        """The key the panel's open note is asked of the queue under, as a change in hand names it."""
        return open_key(self._token)

    async def open_note_asked(self) -> None:
        """Wait until the ask of the panel's open note has returned, where it was begun; it is then
        in the queue, or was refused. A panel not yet bound has none to wait for."""
        if self._open_noted is not None:
            await asyncio.wait([self._open_noted])

    def bind(self, edit: PanelEdit) -> None:
        """Bind the panel, once posted, to *edit*, the call that edits it, note it open, and
        replace the older panel open on the same thing."""
        self._edit = edit
        if self._open_noted is None:
            self._open_noted = start_background(
                self._change_queue.ask(
                    OPEN,
                    {
                        "token": self._token,
                        "member_named": self._named,
                        "member_id": self._member.id,
                        "what": self._what,
                        "detail": self._lapse_detail,
                    },
                    what=self._note_name,
                    actor=self._member,
                    origin=ChangeOrigin.BOT,
                ),
                name="note a confirmation open",
            )
        self._take_its_place()

    def _take_its_place(self) -> None:
        """Hold this panel as the one open on what it is about, and close the older one where
        no press has claimed it."""
        self._opened_in = contextvars.copy_context()
        older = _OPEN.get(self._about)
        _OPEN[self._about] = self
        if older is None or older is self or older._claimed:
            return
        older._claimed = True
        opened_in = older._opened_in
        assert opened_in is not None  # kept by the `bind` that put it in the store
        opened_in.run(
            start_background,
            older._close_replaced(self._named),
            name="close a replaced confirmation",
        )

    async def _close_replaced(self, by: str) -> None:
        """Close this panel, replaced by the one *by* opened, and record it, whatever the edit
        raises."""
        try:
            try:
                await self.show(None, REPLACED)
            finally:
                await self._record_replaced(by)
        finally:
            self.end()

    async def _close_for(
        self, text: str, *, by: str, because: str, detail: str
    ) -> tuple[str, ...]:
        """Close this panel with *text* for `close_open`, and return its log lines."""
        self._claimed = True
        lines = [closed_line(self._named, self._what, by=by, because=because, detail=detail)]
        try:
            try:
                edited = await self._replace(None, text)
            except (aiohttp.ClientError, OSError):  # a timeout is an OSError
                log.warning("could not close the panel of %s in place", self._what, exc_info=True)
                edited = False
            if not edited:
                lines.append(buttons_not_removed_line(self._named, self._what))
        finally:
            self.end()
        return tuple(lines)

    async def claim(self, interaction: discord.Interaction) -> bool:
        """Claim the panel for the press *interaction*, True where it is the first.

        A press on a panel already claimed is told the confirmation has been answered, seen by
        them alone, and recorded; it does nothing.
        """
        if self._claimed:
            await refuse(interaction, ALREADY_ANSWERED, what=self._what)
            return False
        self._claimed = True
        return True

    async def close(self, interaction: discord.Interaction | None, text: str) -> None:
        """Replace the panel's text with *text*, take its buttons away and stop the view.

        `show`, then `end`.
        """
        self._claimed = True
        try:
            await self.show(interaction, text)
        finally:
            self.end()

    async def show(self, interaction: discord.Interaction | None, text: str) -> None:
        """Replace the panel's text with *text* and take its buttons away, leaving the view running.

        Through *interaction*'s response where it is given and not yet answered, through the bound
        edit otherwise. An edit Discord refuses leaves the buttons on the panel, and one line in
        the log channel says so (`buttons_not_removed_line`): a press of one is refused, and the
        outcome stands. A panel whose press has work still to do, which the view's waiter must
        not outrun, shows what is being done and ends once it is done.
        """
        self._claimed = True
        if not await self._replace(interaction, text):
            await self._output_router.post_log(
                buttons_not_removed_line(self._named, self._what)
            )

    def end(self, *, note: bool = True) -> None:
        """Stop the view and, unless *note* is False, note the panel ended, in the background.

        *note* is False for a panel whose act has just cleared the record of its open note and
        left no queue to ask an end in (a pack): the end is then never asked, whichever way the
        view ends after.
        """
        if _OPEN.get(self._about) is self:
            del _OPEN[self._about]
        self.stop()
        if note:
            self._note_ended()
        else:
            self._end_noted = True

    def _note_ended(self) -> None:
        """Note the confirmation ended, once, in the background, behind its open's ask."""
        if self._open_noted is None or self._end_noted:
            return
        self._end_noted = True
        start_background(self._ask_ended(self._open_noted), name="note a confirmation ended")

    async def _ask_ended(self, opened: asyncio.Task[None]) -> None:
        """Ask for the end to be noted once *opened*'s ask has returned, whatever became of it."""
        await asyncio.wait([opened])
        await self._change_queue.ask(
            END,
            {"token": self._token},
            what=self._note_name,
            actor=self._member,
            origin=ChangeOrigin.BOT,
        )

    async def _replace(self, interaction: discord.Interaction | None, text: str) -> bool:
        """Edit the panel to say *text*, with no buttons; whether Discord took the edit."""
        try:
            if interaction is not None and not interaction.response.is_done():
                await interaction.response.edit_message(content=text, view=None)
            elif self._edit is not None:
                await self._edit(content=text, view=None)
            else:
                log.warning("the panel of %s was closed with no edit bound to it", self._what)
                return False
        except discord.HTTPException:
            log.warning("could not close the panel of %s in place", self._what, exc_info=True)
            return False
        return True

    async def on_timeout(self) -> None:
        """Nobody answered in time: close the panel with its lapse, and record it.

        A panel a press has claimed is the press's to close, and a lapse does nothing to it.
        """
        if self._claimed:
            return
        self._claimed = True
        await self.close(None, self._lapse_text)
        await self._record_lapse()

    async def _record_lapse(self) -> None:
        """Record the lapse in the log channel; a panel whose league may have no log channel
        records it elsewhere.

        `post_log` keeps a line it cannot post for retry, and raises nothing the panel need
        answer: the lapse has already closed it.
        """
        await self._output_router.post_log(
            abandoned_line(self._named, self._what, lapsed=True, detail=self._lapse_detail)
        )

    async def _record_replaced(self, by: str) -> None:
        """Record in the log channel that the panel *by* opened has replaced this one; a panel
        whose league may have no log channel records it elsewhere."""
        await self._output_router.post_log(replaced_line(self._named, self._what, by=by))


class ConfirmOrKeepView(OneShotView):
    """A private panel offering the act's button, or "Keep it", which keeps things as they are.

    The act's button (*confirm_label*, danger unless *confirm_style* says otherwise: an act that
    destroys nothing, as switching a daily update on, is green) is answered by `_on_confirm`, which the subclass
    holds. "Keep it" closes the panel (`KEPT`), does nothing and records the cancel in the log. A
    press by anyone but the member who opened the panel is refused, and the panel is left as it
    was; a second press is refused as `claim` refuses it.

    **Its closing words say only that nothing was done from this confirmation**, and claim nothing
    of how things stand, since the same change may have been made another way while the panel
    stood. They are composed here from *again*, what to do again if it is still needed, as a
    sentence with no full stop ("Run `/signup close` again"), which also names the target where
    the core specification asks for it, as for a round's or a division's cancellation. The lapsed
    panel says it, and so does the detail beneath the cancel or the lapse in the log, which the
    open note holds too.

    *Rejected:* reading the state as the panel closes and saying what it finds. It needs wordings
    for each panel and a lookup that can fail; and a lapse recorded at the next start is written
    from the detail stored as the panel opened, so it could not carry a state read as the panel
    closes.

    The change is named by *what*, as the log and the queue's notes call it; *named_as_panel* is
    `OneShotView`'s, for a panel no command opened.

    Who may press is `_may_confirm` and `_may_keep`, which refuse the press themselves where they
    answer False: the member who opened the panel, unless a subclass holds its own rule (the
    review clear panels, which are a league manager's).
    """

    def __init__(
        self,
        *,
        change_queue: ChangeQueue,
        output_router: OutputRouter,
        member: discord.abc.User,
        what: str,
        about: str,
        confirm_label: str,
        again: str,
        confirm_style: discord.ButtonStyle = discord.ButtonStyle.danger,
        named_as_panel: bool = False,
        timeout: float = 120,
    ) -> None:
        advice = f"{again} if it is still needed."
        not_done_detail = f"Nothing was done from this confirmation. {advice}"
        super().__init__(
            change_queue=change_queue,
            output_router=output_router,
            member=member,
            what=what,
            lapse_detail=not_done_detail,
            lapse_text=f"⏱️ This confirmation lapsed. Nothing was done from it. {advice}",
            named_as_panel=named_as_panel,
            timeout=timeout,
            about=about,
        )
        self._not_done_detail = not_done_detail
        self.confirm.label = confirm_label
        self.confirm.style = confirm_style

    @discord.ui.button(label="Confirm", style=discord.ButtonStyle.danger)
    async def confirm(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if not await self._may_confirm(interaction, button):
            return
        if not await self.claim(interaction):
            return
        await self._on_confirm(interaction)

    async def _on_confirm(self, interaction: discord.Interaction) -> None:
        """Carry out the act the press of its button asks, the press already claimed.

        It closes the panel, and ends the view whichever way the press goes: left running, it
        would lapse two minutes later and record that nothing was done from it.
        """
        raise NotImplementedError

    @discord.ui.button(label="Keep it", style=discord.ButtonStyle.secondary)
    async def cancel(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if not await self._may_keep(interaction, button):
            return
        if not await self.claim(interaction):
            return
        # Closed first, which stops the view, so that a reply that cannot be sent is not followed
        # by a lapse too.
        await self.close(interaction, KEPT)
        await self._record_cancel(interaction)

    async def _record_cancel(self, interaction: discord.Interaction) -> None:
        """Record the cancel in the log channel; a panel whose league may have no log channel
        records it elsewhere."""
        await record_abandoned(
            bot_of(interaction),
            interaction.user,
            what=self._what,
            lapsed=False,
            detail=self._not_done_detail,
        )

    async def _may_confirm(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> bool:
        """Whether the press of the act's *button* may go on; a refusal is sent and recorded if not."""
        return await self._is_the_opener(interaction)

    async def _may_keep(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> bool:
        """Whether the press of "Keep it" may go on; a refusal is sent and recorded if not."""
        return await self._is_the_opener(interaction)

    async def _is_the_opener(self, interaction: discord.Interaction) -> bool:
        """Whether *interaction*'s member opened the panel; a refusal is sent and recorded if not."""
        if interaction.user.id == self._member.id:
            return True
        await refuse(interaction, NOT_YOUR_ACTION, what=self._what)
        return False


class AskOnConfirmView(ConfirmOrKeepView):
    """A private panel whose one decision is to ask the change queue one change, or to keep things.

    The act's button closes the panel with "✅ Confirmed. The outcome follows." and asks the queue
    *question_kind* with *payload*, **through the press**, so that the queue's acknowledgement and
    the outcome land on it and the change is judged again as it comes up to run. "Keep it" asks
    nothing (`ConfirmOrKeepView`).

    The queue is asked in *ask_what*'s name, which defaults to *what*: a panel whose cancel and
    lapse are logged as one command, and whose queued act is refused as another (the results
    disable's `/module disable` and `/module disable results`), names the second here. The queue
    keeps that name with the change, for every line it writes of it later. A press refused as the
    queue is asked, and a fault in the press, are named *refusal_what*, which defaults to
    *ask_what*: a change the queue names apart from the command that asked it (the confirmed
    `/signup close`, kept as "Closing signups" as the unconfirmed and the timed close are) names
    the command here.

    The payload asked is `_payload_at_press`'s, which is *payload* unless a subclass adds to it
    what only the press can know (the purge's time).
    """

    def __init__(
        self,
        *,
        change_queue: ChangeQueue,
        output_router: OutputRouter,
        member: discord.abc.User,
        what: str,
        about: str,
        question_kind: str,
        payload: dict[str, Any],
        confirm_label: str,
        again: str,
        confirm_style: discord.ButtonStyle = discord.ButtonStyle.danger,
        ask_what: str | None = None,
        refusal_what: str | None = None,
        timeout: float = 120,
    ) -> None:
        super().__init__(
            change_queue=change_queue,
            output_router=output_router,
            member=member,
            what=what,
            confirm_label=confirm_label,
            again=again,
            confirm_style=confirm_style,
            timeout=timeout,
            about=about,
        )
        self._question_kind = question_kind
        self._payload = payload
        self._ask_what = ask_what or what
        self._refusal_what = refusal_what or self._ask_what

    def _payload_at_press(self) -> dict[str, Any]:
        """The payload the press asks the queue: *payload*, which a subclass may add to."""
        return dict(self._payload)

    async def _on_confirm(self, interaction: discord.Interaction) -> None:
        # A fault anywhere in the press is reported naming the change, and the view ends whichever
        # way the press goes: left running, it would lapse two minutes later and record that
        # nothing was done from it beside the failure already recorded for the same press.
        try:
            await self.close(interaction, CONFIRMED)
            await self._change_queue.ask(
                self._question_kind,
                self._payload_at_press(),
                interaction=interaction,
                what=self._ask_what,
                refusal_what=self._refusal_what,
            )
        except Exception as exc:  # noqa: BLE001 — reported here, naming the change
            await report_failure(interaction, exc, what=self._refusal_what)
        finally:
            self.end()
