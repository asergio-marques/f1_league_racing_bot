"""The needs a channel's use asks for, and the ways out a module gives beside them
(`core/models/channel_needs.py`).

A need is a plain (attribute, name) pair wherever it is compared or unpacked, and may carry a way
out its own module words; core offers that way out in a refusal and words nothing of its own.
The signup entry points drive this through the base role's ping (`test_window_changes.py`,
`test_signup_channel_command.py`); these pin it for any module's need.
"""
from __future__ import annotations

from leaguebot.core.models.channel_needs import (
    ATTACH,
    SEND,
    VIEW,
    Need,
    other_ways_out,
    ways_out_of,
)
from tests.support.channel_faults import server_holding

#: A need another module might state, with a way out of its own beside the permission.
ATTACH_OR_TEXT = Need("attach_files", "Attach Files", alternative="switch the output to text")
#: A need with no way out beside the permission.
PLAIN_SEND = Need("send_messages", "Send Messages")


async def test_a_need_carries_its_own_way_out_and_core_words_only_what_it_is_handed():
    """A need offering 'switch the output to text' beside Attach Files, and a plain Send
    Messages, are compared, unpacked and asked for their ways out; channel 100 is then judged
    against them, once lacking both permissions and once holding every one."""
    from leaguebot.core.services.seasons.approval_checks import channel_presence

    # A need reads, compares and hashes as its bare pair, whatever way out it carries.
    assert ATTACH_OR_TEXT == ATTACH and hash(ATTACH_OR_TEXT) == hash(ATTACH)
    assert PLAIN_SEND == SEND and PLAIN_SEND.alternative == ""
    attribute, name = ATTACH_OR_TEXT
    assert (attribute, name) == ("attach_files", "Attach Files")
    assert ATTACH in (VIEW, PLAIN_SEND, ATTACH_OR_TEXT)

    # Only a missing need with a way out offers one, in the order the needs ask for them.
    needs = (VIEW, PLAIN_SEND, ATTACH_OR_TEXT)
    assert ways_out_of(needs, ["Send Messages", "Attach Files"]) == (
        ("Attach Files", "switch the output to text"),
    )
    assert ways_out_of(needs, ["Send Messages"]) == ()
    assert ways_out_of(needs, []) == ()
    second = Need("embed_links", "Embed Links", alternative="post it plain")
    assert ways_out_of((second, ATTACH_OR_TEXT), ["Attach Files", "Embed Links"]) == (
        ("Embed Links", "post it plain"),
        ("Attach Files", "switch the output to text"),
    )

    # The clause words only what it is handed: a way out answering everything missing is offered
    # beside giving the bot it, and one answering only part of it is worded against its own
    # permission, so that it never reads as answering Send Messages too.
    way = (("Attach Files", "switch the output to text"),)
    assert other_ways_out(["Send Messages"], ()) == ""
    assert other_ways_out(["Send Messages"], (), only=True) == ""
    assert other_ways_out(["Attach Files"], way) == ", switch the output to text"
    assert other_ways_out(["Attach Files"], way, only=True) == " or switch the output to text"
    scoped = " (or, for Attach Files, switch the output to text)"
    assert other_ways_out(["Send Messages", "Attach Files"], way) == scoped
    assert other_ways_out(["Send Messages", "Attach Files"], way, only=True) == scoped

    # Judging a channel carries the ways out of what it lacks, and none where it lacks nothing.
    unusable = await channel_presence(
        server_holding(unusable={100: ("send_messages", "attach_files")}), 100, needs
    )
    assert unusable.state.name == "UNUSABLE"
    assert tuple(unusable.missing) == ("Send Messages", "Attach Files")
    assert unusable.ways_out == (("Attach Files", "switch the output to text"),)
    present = await channel_presence(server_holding(), 100, needs)
    assert (present.state.name, present.ways_out) == ("PRESENT", ())
