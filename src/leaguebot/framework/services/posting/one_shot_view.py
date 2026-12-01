"""The base of every private panel that offers one decision: it closes in place once answered.

A manager's confirmation (`/round amend`, the results disable, a restore, the backup question)
is answered once, and then it is over. `OneShotView` makes that visible: whatever ends the panel,
a press of one of its buttons or the lapse of its time, its text is replaced by what became of it
with no buttons left, so that nothing offers a decision that is no longer open.

**A press claims the panel first** (`claim`). A second press, arriving before the first has closed
the panel, is refused with a reply and recorded, and does nothing: two members cannot both decide.
A lapse after a claim does nothing either; the press owns the panel's ending.

**The panel is closed through the response where the press is not yet answered, and through the
edit it was bound to otherwise** (`bind`): a press the handler has deferred can no longer edit the
message through its response. The edit is discord.py's `edit_original_response` of the command, or
the `edit` of a followup posted with `wait=True`.

**The view is handed what it uses** and looks nothing up on the bot: the change queue, the output
router, the member who opened it, the command as the log line names it (`what`) and the detail of
its lapse. `on_error` is the base's.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Awaitable, Callable

import discord

from leaguebot.framework.services.posting.output_router import OutputRouter
from leaguebot.framework.services.queue.change_queue import ChangeQueue
from leaguebot.framework.utils.league_server import LeagueView
from leaguebot.framework.utils.log_lines import abandoned_line, buttons_not_removed_line, refuse
from leaguebot.framework.utils.member_names import member_named

log = logging.getLogger(__name__)

ALREADY_ANSWERED = "ℹ️ This confirmation has already been answered."

#: Replaces the panel's text and takes its buttons away, as `discord.Message.edit` takes them.
PanelEdit = Callable[..., Awaitable[object]]


class OneShotView(LeagueView):
    """A private panel offering one decision, closed in place by whatever ends it."""

    def __init__(
        self,
        *,
        change_queue: ChangeQueue,
        output_router: OutputRouter,
        member: discord.abc.User,
        what: str,
        lapse_detail: str,
        timeout: float = 120,
    ) -> None:
        super().__init__(timeout=timeout)
        self._change_queue = change_queue
        self._output_router = output_router
        self._member = member
        self._named = member_named(getattr(member, "display_name", None), member.id)
        self._what = what
        self._lapse_detail = lapse_detail
        self._token = uuid.uuid4().hex
        self._edit: PanelEdit | None = None
        self._claimed = False

    def bind(self, edit: PanelEdit) -> None:
        """Bind the panel, once posted, to *edit*, the call that edits it."""
        self._edit = edit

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

        Through *interaction*'s response where it is given and not yet answered, through the bound
        edit otherwise. An edit Discord refuses leaves the buttons on the panel, and one line in
        the log channel says so (`buttons_not_removed_line`): a press of one is refused, and the
        outcome stands.
        """
        self._claimed = True
        try:
            if not await self._replace(interaction, text):
                await self._output_router.post_log(
                    buttons_not_removed_line(self._named, self._what)
                )
        finally:
            self.stop()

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
        await self.close(None, f"⏱️ This confirmation lapsed. {self._lapse_detail}")
        # `post_log` keeps a line it cannot post for retry, and raises nothing the panel need
        # answer: the lapse has already closed it.
        await self._output_router.post_log(
            abandoned_line(self._named, self._what, lapsed=True, detail=self._lapse_detail)
        )
