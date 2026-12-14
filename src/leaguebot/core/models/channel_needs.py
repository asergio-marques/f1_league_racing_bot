"""The permissions a channel the bot saves needs it to hold: plain data, read wherever a channel
is judged before the bot posts to it or confirms it (`approval_checks.channel_presence`).

A need is a pair, the attribute `discord.Permissions` holds it under and the name Discord's own
interface gives it, so that a league finds what a line asks for in the channel's settings without
translating. `Needs` is the pairs a channel's use asks for, and each module states its own
channels' in its own services, from the named permissions here. A need may carry a way out beside
giving the bot the permission (`Need.alternative`), which the module that states the need words;
a refusal for the permission offers it (`other_ways_out`), worded against that permission where
another is missing beside it, and holds no rule of its own about it.

**Where each answer comes from.** View Channel and Send Messages are asked of every channel the bot
posts in. Read Message History is asked where the bot reposts and takes down what it posted
(results, standings, verdicts and the attendance sheet), which finds its last post with it. Embed
Links is asked where the bot posts an embed (the lineup and the check-in call).
Attach Files is asked where the image module could attach a file to the posting, which the module
answers by aspect (`ImageDrawing.aspect_attaches_files`). Manage Channel and Manage Permissions are
asked where the bot sets who may see the channel (the hub, the signup channel).
"""
from __future__ import annotations

from collections.abc import Iterable

#: The permissions a channel's use asks for, in the order a line names them.
Needs = tuple[tuple[str, str], ...]


class Need(tuple[str, str]):
    """One need: the attribute and Discord's name for it, as a plain pair, so that a need reads
    and compares as the pair it is. *alternative*, where the module that states the need gives
    one, is a way out beside giving the bot the permission, worded as it follows "or" in a
    refusal (``let anyone mention the base role``); it takes no part in comparing needs."""

    alternative: str

    def __new__(cls, attribute: str, name: str, *, alternative: str = "") -> "Need":
        need = super().__new__(cls, (attribute, name))
        need.alternative = alternative
        return need


#: A need the check asked for and the bot lacked: its permission's name and the way out its module
#: gave it (`Need.alternative`), carried by the answer (`Presence.ways_out`) to the line that words it.
WayOut = tuple[str, str]

VIEW: tuple[str, str] = ("view_channel", "View Channel")
SEND: tuple[str, str] = ("send_messages", "Send Messages")
READ_HISTORY: tuple[str, str] = ("read_message_history", "Read Message History")
EMBED: tuple[str, str] = ("embed_links", "Embed Links")
ATTACH: tuple[str, str] = ("attach_files", "Attach Files")
MANAGE_CHANNEL: tuple[str, str] = ("manage_channels", "Manage Channel")
MANAGE_PERMISSIONS: tuple[str, str] = ("manage_roles", "Manage Permissions")


def ways_out_of(needs: Needs, missing: Iterable[str]) -> tuple[WayOut, ...]:
    """The ways out *needs* offers for the permissions in *missing* (the names Discord gives
    them): each missing need that carries an alternative, in the order *needs* asks for them."""
    lacking = set(missing)
    return tuple(
        (name, need.alternative)
        for need in needs
        if isinstance(need, Need) and need.alternative and (name := need[1]) in lacking
    )


def other_ways_out(
    missing: Iterable[str], ways_out: Iterable[WayOut], *, only: bool = False
) -> str:
    """The clause a refusal adds, after the bot's *missing* permissions (the names Discord gives
    them), for the *ways_out* the module that asked for them gave (`ways_out_of`). Empty where there
    are none, so that a line can carry it unconditionally: ``give the bot them{clause}, or ...``.

    Where every missing permission has a way out, the clause offers them beside giving the bot the
    permissions: as a further choice (``give the bot them, {way}, or ...``), or, on a line that
    offers no way out beside it (*only*), as the alternative, with no comma, so that the two ways
    read as either one and not as two steps (``give the bot them or {way}``). Where another
    permission is missing too, a way out is worded against the permission it stands in for
    (``give the bot them (or, for {name}, {way})``), whatever *only* holds, so that a league taking
    it does not read it as answering what it leaves missing."""
    ways = list(ways_out)
    if not ways:
        return ""
    if set(missing) - {name for name, _way in ways}:
        return " (or, " + "; ".join(f"for {name}, {way}" for name, way in ways) + ")"
    return (" or " if only else ", ") + " or ".join(way for _name, way in ways)


def attaching(needs: Needs, attaches: bool) -> Needs:
    """*needs* with Attach Files added where *attaches*, and not twice where *needs* already
    holds it. Judging a channel for an output about to be switched to a picture counts the output
    as one, whatever its switch holds now, so the answer asks for the file a picture attaches."""
    if attaches and ATTACH not in needs:
        return needs + (ATTACH,)
    return needs
