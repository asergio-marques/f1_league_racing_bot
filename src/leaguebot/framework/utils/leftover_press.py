"""A press on a button or menu no view answers any longer is answered and recorded.

A one-shot panel stops once it is answered or lapses, and every view in memory is lost at a
restart, so a button can outlive the view that answered it. Discord would then tell the member
"This interaction failed", and nothing would be recorded. The bot's view store answers such a press
instead (`LeagueViewStore`), and every module's, since none of them is asked to.

**The answer.** The press is admitted as `LeagueView` admits it: one from a server not the league's
is refused as that refuses it, and while no server is claimed, with the unclaimed refusal; neither
reaches the log channel. Then:

- on a **private message** (an ephemeral panel, which only the member who opened it sees) the
  panel's text becomes the refusal, "⛔ This is no longer in use. Nothing was changed.", with no
  buttons, so that nothing is left to press. That edit is the only reply. Where Discord will not
  make it, the refusal goes to the member privately instead;
- on a **public message** the refusal goes to the member privately and the message is left as it
  is, since others may still hold a live button on it, as on the hub's panel.

Each is recorded in the log channel, naming the member and the control by its label, or a menu by
its placeholder, read from the message the press came on. A fault in the answer is reported as any
button's is (`report_failure`).

**Why the view store, and not an `on_interaction` listener.** A listener hears every press, those a
live view answers too, and cannot tell a stopped view from a live one: the view store's own lookup
is the one place that knows whether a view took the press. `ViewStore.dispatch_view` is a private
seam of discord.py, so `LeagueViewStore` calls discord.py's own dispatch first, then repeats its two
lookups (by the message's id, then by none) to see whether anything answered, counting an item with
no view, or one whose view has stopped, as no match; a dynamic item whose pattern fits the id is a
match. Where nothing matched it starts the answer in the background. `test_leftover_press.py` runs
a press through the real `ConnectionState.parse_interaction_create`, so that a discord.py whose
dispatch moved fails a test, not a league.

**Installed in `create_bot`**, straight after the bot is made and before any view is added, by
`install_leftover_press`, which replaces the view store the connection state made: a view added to
the old store would be lost. Nothing is declared on `LeagueBot` for it.
"""

from __future__ import annotations

import logging
from typing import Any

import discord
from discord.ui.view import ViewStore

from leaguebot.framework.utils.background import start_background
from leaguebot.framework.utils.interaction_errors import describe, report_failure
from leaguebot.framework.utils.league_bot import LeagueBot, bot_of
from leaguebot.framework.utils.league_server import admits
from leaguebot.framework.utils.log_lines import record_refusal, refuse

log = logging.getLogger(__name__)

LEFTOVER = "⛔ This is no longer in use. Nothing was changed."

#: What the log channel's line gives as the reason.
_REASON = "this is no longer in use"


def _control_named(interaction: discord.Interaction) -> str:
    """The control pressed as the log channel names it: a button's label, a menu's placeholder, or
    the control's id where the message shows neither."""
    custom_id = str(dict(interaction.data or {}).get("custom_id", ""))
    message = interaction.message
    for row in () if message is None else message.components:
        for component in getattr(row, "children", ()):
            if getattr(component, "custom_id", None) != custom_id:
                continue
            name = getattr(component, "label", None) or getattr(component, "placeholder", None)
            if name:
                return str(name)
    return custom_id


async def answer_leftover_press(interaction: discord.Interaction) -> None:
    """Answer the press *interaction*, which no view answers, and record it.

    The module docstring says how.
    """
    what = f"a press of `{_control_named(interaction)}`"
    try:
        if not await admits(bot_of(interaction), interaction, while_unclaimed=False):
            return
        message = interaction.message
        if message is not None and message.flags.ephemeral:
            try:
                await interaction.response.edit_message(content=LEFTOVER, view=None)
            except discord.HTTPException:
                log.warning("could not turn %s's panel into a refusal", what, exc_info=True)
            else:
                await record_refusal(
                    bot_of(interaction), interaction.user, what=what, reason=_REASON
                )
                return
        await refuse(interaction, LEFTOVER, what=what, reason=_REASON)
    except Exception as error:  # noqa: BLE001 — a failed answer is reported as any button's is
        await report_failure(interaction, error, what=describe(interaction))


class LeagueViewStore(ViewStore):
    """discord.py's view store, answering a press that nothing answers (the module docstring)."""

    def dispatch_view(
        self, component_type: int, custom_id: str, interaction: discord.Interaction[Any]
    ) -> None:
        super().dispatch_view(component_type, custom_id, interaction)
        if not self._answers(component_type, custom_id, interaction):
            start_background(answer_leftover_press(interaction), name="answer a leftover press")

    def _answers(
        self, component_type: int, custom_id: str, interaction: discord.Interaction[Any]
    ) -> bool:
        """Whether a view or a dynamic item took the press, by `ViewStore.dispatch_view`'s own
        lookups: the message's id, then none."""
        if any(pattern.fullmatch(custom_id) for pattern in self._dynamic_items):
            return True
        message = interaction.message
        key = (component_type, custom_id)
        entities: list[int | None] = [] if message is None else [message.id]
        for entity in (*entities, None):
            item = self._views.get(entity, {}).get(key)
            if item is not None and item.view is not None and not item.view.is_finished():
                return True
        return False


def install_leftover_press(bot: LeagueBot) -> None:
    """Make *bot*'s connection use `LeagueViewStore`, before any view is added to it."""
    state = bot._connection
    state._view_store = LeagueViewStore(state)
