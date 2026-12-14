"""The permissions a channel the bot saves needs it to hold: plain data, read wherever a channel
is judged before the bot posts to it or confirms it (`approval_checks.channel_presence`).

A need is a pair, the attribute `discord.Permissions` holds it under and the name Discord's own
interface gives it, so that a league finds what a line asks for in the channel's settings without
translating. `Needs` is the pairs a channel's use asks for, and each module states its own
channels' in its own services, from the named permissions here.

**Where each answer comes from.** View Channel and Send Messages are asked of every channel the bot
posts in. Read Message History is asked where the bot reposts and takes down what it posted
(results, standings, verdicts and the attendance sheet), which finds its last post with it. Embed
Links is asked where the bot posts an embed (the lineup, the check-in call and the signup post).
Attach Files is asked where the image module could attach a file to the posting, which the module
answers by aspect (`ImageDrawing.aspect_attaches_files`). Manage Channel and Manage Permissions are
asked where the bot sets who may see the channel (the hub, the signup channel). Mention @everyone,
@here and All Roles is asked of the signup channel alone, and only where the base role the
signups-open post pings does not allow anyone to mention it (`signup/services/channel_uses.py`);
`other_ways_out` words the second way out a refusal for it names.
"""
from __future__ import annotations

from collections.abc import Iterable

#: The permissions a channel's use asks for, in the order a line names them.
Needs = tuple[tuple[str, str], ...]

VIEW: tuple[str, str] = ("view_channel", "View Channel")
SEND: tuple[str, str] = ("send_messages", "Send Messages")
READ_HISTORY: tuple[str, str] = ("read_message_history", "Read Message History")
EMBED: tuple[str, str] = ("embed_links", "Embed Links")
ATTACH: tuple[str, str] = ("attach_files", "Attach Files")
MANAGE_CHANNEL: tuple[str, str] = ("manage_channels", "Manage Channel")
MANAGE_PERMISSIONS: tuple[str, str] = ("manage_roles", "Manage Permissions")
MENTION_ROLES: tuple[str, str] = ("mention_everyone", "Mention @everyone, @here and All Roles")


def other_ways_out(missing: Iterable[str], *, only: bool = False) -> str:
    """The clause a refusal adds, after the bot's missing permissions, where *missing* (the names
    Discord gives them) holds Mention @everyone, @here and All Roles: the base role can be let be
    mentioned by anyone instead, which needs no permission of the bot. Empty otherwise, so that a
    line can carry it unconditionally: ``give the bot them{other_ways_out(missing)}, or ...``.

    A line that offers no way out beside it (*only*) gets the clause as the alternative, with no
    comma, so that the two ways read as either one and not as two steps: ``give the bot them or
    let anyone mention the base role``."""
    if MENTION_ROLES[1] not in missing:
        return ""
    return " or let anyone mention the base role" if only else ", let anyone mention the base role"


def attaching(needs: Needs, attaches: bool) -> Needs:
    """*needs* with Attach Files added where *attaches*, and not twice where *needs* already
    holds it. Judging a channel for an output about to be switched to a picture counts the output
    as one, whatever its switch holds now, so the answer asks for the file a picture attaches."""
    if attaches and ATTACH not in needs:
        return needs + (ATTACH,)
    return needs
