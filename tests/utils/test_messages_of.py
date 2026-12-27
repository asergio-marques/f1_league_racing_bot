"""`messages_of` dividing a post's text into the messages Discord accepts.

A post is handed over as a list of pieces, or as one string, which counts as its lines, each with
the lines indented beneath it. A text of up to 2,000 characters is one message. A longer one is
divided between pieces, as many to a message as fit in 1,990 characters; only a piece too long for
one message is itself divided.
"""
from __future__ import annotations

import pytest

#: The most characters Discord takes in a message, and the most a divided text's messages hold.
WHOLE, DIVIDED = 2000, 1990

NOT_YET = "#1117: messages_of, which divides a post's text, does not exist yet"

ROUNDS = [f"**Round {n}** — Silverstone Circuit — <t:{1790000000 + n * 604800}:F>"
          for n in range(1, 61)]
SHORT_CALENDAR = "\n".join(ROUNDS[:5])
#: Eighteen days of signup slots, each a heading over its times: one piece apiece.
SLOTS = [f"**Day {n}**\n" + "\n".join(f"• Slot {n}.{hour} — {hour}:00 UTC" for hour in range(10, 20))
         for n in range(1, 19)]


def _squeezed(text: str) -> str:
    """*text* without its spaces and line breaks, which a seam between two messages may drop."""
    return "".join(text.split())


@pytest.mark.xfail(strict=True, reason=NOT_YET)
@pytest.mark.parametrize("text, message", [
    pytest.param(SHORT_CALENDAR, SHORT_CALENDAR, id="a short calendar"),
    pytest.param(ROUNDS[:5], SHORT_CALENDAR, id="a short calendar in pieces"),
    pytest.param("x" * 999 + "\n" + "y" * 1000, "x" * 999 + "\n" + "y" * 1000,
                 id="exactly 2,000 characters"),
])
def test_a_text_that_fits_is_one_message_unchanged(text, message):
    """A calendar of five rounds, as one string and as five pieces, and a text of exactly 2,000
    characters: each is one message, holding the text as it is."""
    from leaguebot.utils.messages import messages_of

    assert messages_of(text) == [message]


@pytest.mark.xfail(strict=True, reason=NOT_YET)
@pytest.mark.parametrize("text, pieces, joint", [
    pytest.param("\n".join(ROUNDS), ROUNDS, "\n", id="lines"),
    pytest.param("x" * 1000 + "\n" + "y" * 1000, ["x" * 1000, "y" * 1000], "\n",
                 id="one character over a message"),
    pytest.param(SLOTS, SLOTS, "\n", id="a list of pieces"),
    pytest.param([part for slot in SLOTS for part in (slot, "")][:-1], SLOTS, "\n\n",
                 id="blocks with blank lines between"),
])
def test_each_message_takes_as_many_whole_pieces_as_fit_in_order(text, pieces, joint):
    """A calendar of sixty lines, a text of 2,001 characters, eighteen days of slots given as
    pieces, and the same with an empty piece, a blank line, between each: every piece arrives
    whole, once and in order, every message fits in 1,990 characters, and none has room left for
    the piece that opens the next."""
    from leaguebot.utils.messages import messages_of

    messages = messages_of(text)

    assert len(messages) > 1
    assert all(len(message) <= DIVIDED for message in messages)
    left = list(pieces)
    for number, message in enumerate(messages):
        held: list[str] = []
        while left and joint.join([*held, left[0]]) in message:
            held.append(left.pop(0))
        assert held and message.strip("\n") == joint.join(held)
        if number + 1 < len(messages):
            assert len(joint.join([*held, left[0]])) > DIVIDED
    assert left == []


@pytest.mark.xfail(strict=True, reason=NOT_YET)
@pytest.mark.parametrize("heading, groups", [
    pytest.param([], [f"Round {n} — Monza\n  Sprint: <t:{1790000000 + n}:F>, five laps\n"
                      f"  Feature: <t:{1790007200 + n}:F>, full distance" for n in range(1, 41)],
                 id="rounds, each over its sessions"),
    pytest.param(["**Image output**"],
                 [f"  ❌ Output {n:02}\n      ↳ Switched off: " + "x" * 40
                  + "\n      ↳ Its template is missing: " + "y" * 40 for n in range(1, 31)],
                 id="a heading over outputs, each over its reasons"),
])
def test_a_line_and_the_lines_beneath_it_stay_together_where_they_fit(heading, groups):
    """One string too long for a message. Forty rounds, each a line with two indented beneath it;
    and a season review's image section, a heading over thirty outputs, each with two reasons
    indented further beneath it. Every round arrives in one message with its sessions, and every
    output in one message with its reasons, the heading on the first message alone, above the
    first output."""
    from leaguebot.utils.messages import messages_of

    text = "\n".join([*heading, *groups])

    messages = messages_of(text)

    assert len(messages) > 1
    assert all(len(message) <= DIVIDED for message in messages)
    assert all(any(group in message for message in messages) for group in groups)
    assert messages[0].startswith("\n".join([*heading, groups[0]]))
    assert "\n".join(messages) == text


@pytest.mark.xfail(strict=True, reason=NOT_YET)
def test_only_a_piece_too_long_for_one_message_is_divided():
    """Three pieces: a short one, a heading with sixty lines beneath it, some 3,000 characters,
    and another short one. The short ones arrive whole; the long one is divided between the lines
    beneath its heading, none of them cut, and nothing is lost or put out of order."""
    from leaguebot.utils.messages import messages_of

    before = "**Division 1**\nTier 1, on Mondays"
    after = "**Division 2**\nTier 2, on Tuesdays"
    beneath = [f"  Reserve {n:02d} — seated in no team this season" for n in range(1, 61)]

    messages = messages_of([before, "\n".join(["**Reserves**", *beneath]), after])

    assert len(messages) > 1
    assert all(len(message) <= DIVIDED for message in messages)
    assert messages[0].startswith(before)
    assert messages[-1].endswith(after)
    assert "\n".join(messages) == "\n".join([before, "**Reserves**", *beneath, after])


#: A team of 120 drivers on one line, every tenth a test driver, whose name follows its mention.
_DRIVERS = [f"<@{900000000000000000 + n}>" + (" (Liam Lavoie)" if n % 10 == 0 else "")
            for n in range(1, 121)]
_TEAM = "**Echo Racing** (<@&700000000000000001>): " + ", ".join(_DRIVERS)
_SENTENCE = " ".join(f"contact{n} at the first corner" for n in range(1, 121))
_WORD = "w" * 4500


@pytest.mark.xfail(strict=True, reason=NOT_YET)
@pytest.mark.parametrize("line, whole", [
    pytest.param(_TEAM, _DRIVERS, id="a team of 120 drivers"),
    pytest.param(_SENTENCE, _SENTENCE.split(), id="a long sentence"),
    pytest.param(_WORD, None, id="one unbroken word"),
])
def test_an_overlong_line_is_divided_before_a_mention_then_at_a_space_then_at_the_limit(
    line, whole,
):
    """One line too long for a message. A team of 120 drivers, some of them test drivers named
    after their mention, is divided before a mention alone, so no name is parted from its mention;
    a sentence naming nobody is divided at a space, no word cut; a word of 4,500 characters is cut
    at the limit. Nothing is lost or put out of order."""
    from leaguebot.utils.messages import messages_of

    messages = messages_of(line)

    assert len(messages) == len(line) // DIVIDED + 1
    assert all(len(message) <= DIVIDED for message in messages)
    assert _squeezed("".join(messages)) == _squeezed(line)
    if whole is None:
        assert [len(message) for message in messages[:-1]] == [DIVIDED] * (len(messages) - 1)
    else:
        assert all(any(each in message for message in messages) for each in whole)
    if line is _TEAM:
        assert all(message.startswith("<@") for message in messages[1:])
