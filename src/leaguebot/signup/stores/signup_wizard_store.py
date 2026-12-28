"""Every write to the signup wizard's rows (`signup_wizard_records`), one to an account: where its signup
stands, the channel it is made in, and which posts there may still be pressed.

A row that names a channel goes only with that channel, a pack excepted, so that a row names a channel only
while the channel may stand.
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any

import aiosqlite


async def save_wizard(
    db: aiosqlite.Connection,
    *,
    discord_user_id: str,
    wizard_state: str,
    signup_channel_id: int | None,
    snapshot_json: str | None,
    draft_answers: dict[str, Any],
    current_lap_track_index: int,
    last_activity_at: str,
) -> None:
    """Insert or update a driver's wizard row.

    A signup that begins or goes on is not held, so the row's ``held_until`` is cleared. The
    row's ``review_panel_message_id``, and its ``correction_choices_message_id`` with the
    ``correction_offered_at`` written beside it, are kept only where the channel is the one
    they were posted in: a signup that takes the row over in a new channel, while the old one
    is still held, leaves no panel or correction choices of the old channel to be pressed as
    the new signup's latest. A row
    is created at the moment of its first activity, so *last_activity_at* stamps both.
    *snapshot_json* is the configuration as `SignupModuleService._snapshot_to_dict` freezes it, already
    encoded, so that a job which made it can hand it on in its result.
    """
    await db.execute(
        """
        INSERT INTO signup_wizard_records
            (discord_user_id, wizard_state, signup_channel_id,
             config_snapshot_json, draft_answers_json, current_lap_track_index,
             last_activity_at, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(discord_user_id) DO UPDATE SET
            wizard_state             = excluded.wizard_state,
            signup_channel_id        = excluded.signup_channel_id,
            config_snapshot_json     = excluded.config_snapshot_json,
            draft_answers_json       = excluded.draft_answers_json,
            current_lap_track_index  = excluded.current_lap_track_index,
            last_activity_at         = excluded.last_activity_at,
            held_until               = NULL,
            review_panel_message_id  = CASE
                WHEN signup_channel_id IS excluded.signup_channel_id
                THEN review_panel_message_id END,
            correction_offered_at    = CASE
                WHEN signup_channel_id IS excluded.signup_channel_id
                THEN correction_offered_at END,
            correction_choices_message_id = CASE
                WHEN signup_channel_id IS excluded.signup_channel_id
                THEN correction_choices_message_id END
        """,
        (
            discord_user_id,
            wizard_state,
            signup_channel_id,
            snapshot_json,
            json.dumps(draft_answers),
            current_lap_track_index,
            last_activity_at,
            last_activity_at,
        ),
    )


async def end_wizard(db: aiosqlite.Connection, discord_user_id: str) -> None:
    """Mark a driver's signup over.

    The wizard is unengaged, so a restart's recovery never re-arms or expires it. The signup
    channel is kept: the channel's deletion still reads it. A driver with no wizard record is
    nothing to end.
    """
    await db.execute(
        "UPDATE signup_wizard_records SET wizard_state = 'UNENGAGED' "
        "WHERE discord_user_id = ?",
        (discord_user_id,),
    )


async def hold_until(db: aiosqlite.Connection, discord_user_id: str, until: datetime) -> None:
    """Record that the hold on a driver's signup channel runs out at *until*. The channel's deletion is due
    from then and not before, whether its timer survived a restart or not; the row's next save as a wizard
    clears it (`save_wizard`)."""
    await db.execute(
        "UPDATE signup_wizard_records SET held_until = ? WHERE discord_user_id = ?",
        (until.isoformat(), discord_user_id),
    )


async def set_correction_choices(
    db: aiosqlite.Connection,
    discord_user_id: str,
    offered_at: str | None,
    message_id: int | None,
) -> None:
    """Record the correction choices standing for a driver: when they were posted and the message carrying
    them. The five minutes a manager has to choose run from that moment, and a press on the choices of any
    other message is of an earlier request. Both None clears them, where no choices stand."""
    await db.execute(
        "UPDATE signup_wizard_records SET correction_offered_at = ?, "
        "correction_choices_message_id = ? WHERE discord_user_id = ?",
        (offered_at, message_id, discord_user_id),
    )


async def set_review_panel(
    db: aiosqlite.Connection, discord_user_id: str, message_id: int
) -> None:
    """Record the message that carries a driver's latest review panel's buttons, in the save that marks the
    panel's posting done. A press on any other review panel of the driver's is the press of a replaced one.
    The wizard's own saves in the same channel leave it, so it outlives the wizard's end at submission; a
    save in a new channel clears it (`save_wizard`)."""
    await db.execute(
        "UPDATE signup_wizard_records SET review_panel_message_id = ? "
        "WHERE discord_user_id = ?",
        (message_id, discord_user_id),
    )


async def rekey_wizard(db: aiosqlite.Connection, replaced: str, new: str) -> None:
    """Hand the row of the account *replaced* to the account *new*, a row *new* already had, which it would
    collide with, deleted."""
    await delete_wizard(db, new)
    await db.execute(
        "UPDATE signup_wizard_records SET discord_user_id = ? WHERE discord_user_id = ?",
        (new, replaced),
    )


async def delete_wizard(db: aiosqlite.Connection, discord_user_id: str) -> None:
    """Delete a driver's wizard row, in the save that records the deletion of the channel it names, where it
    names one."""
    await db.execute(
        "DELETE FROM signup_wizard_records WHERE discord_user_id = ?",
        (discord_user_id,),
    )


async def delete_all_wizards(db: aiosqlite.Connection) -> int:
    """Delete every wizard row, as the bot leaves the server; how many there were."""
    return (await db.execute("DELETE FROM signup_wizard_records")).rowcount
