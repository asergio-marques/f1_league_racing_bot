"""A picture's render notices as image hands them back to core and the modules (#635): grouped
by kind beneath a heading in plain words, a lone notice naming its field. The job's log line and
the command's reply carry them as they came, and never bullet them a second time."""

from __future__ import annotations

from typing import Any

#: The words of the one notice a picture is drawn with below, to find the log line holding it by.
NOTICE = "round 12 did not fit"

#: That notice as the drawing hands it back: its kind's heading, then the notice naming its field.
GROUPED_NOTICE = ("Text set smaller", f"- `round_12_track` — {NOTICE}")

#: Two notices of one kind, Zara's flag and her portrait each falling back, as the drawing hands
#: them back: the kind's heading counting them, then each naming its field.
ZARA_FALLBACKS = (
    "Artwork not supplied by the league ×2",
    "- `driver_flag_1` — a fallback flag stood in for Zara's",
    "- `driver_portrait_1` — a fallback portrait stood in for Zara's",
)

#: The one notice each forecast and each check-in call is drawn with by `drawn_with_a_notice`.
TRACK_NOTICE = ("Text set smaller", "- `track_name` — the track's name did not fit")


def logged_block(drawn: str, notices: tuple[str, ...] = GROUPED_NOTICE) -> str:
    """The notice block a job's log line ends in for the picture *drawn* ("calendar — Season 3
    Pro"): its heading, then the grouped *notices* exactly as the drawing handed them back."""
    return "\n".join([f"Image render notices — {drawn}:", *notices])


def told_section(
    label: str, link: str | None, notices: tuple[str, ...] = GROUPED_NOTICE
) -> str:
    """The "Image notices" section a reply ends in for one picture, *label*, drawn with the
    grouped *notices*, linked to *link*: the framework's own section, which the reply carries
    whole."""
    from leaguebot.framework.models.change import DrawnNotices
    from leaguebot.framework.utils.log_lines import drawn_notices_section

    return drawn_notices_section([DrawnNotices(label=label, notices=notices, link=link)])


def linked_section(log: Any, notices: dict[str, tuple[str, ...]]) -> str:
    """The one "Image notices" section listing each picture of *notices* (its name, then its
    grouped notices), each linked to the one message of the log channel *log* that holds its
    notices, in the order those messages came."""
    held = {}
    for label, told in notices.items():
        [number] = [number for number, line in enumerate(log.sent, start=1)
                    if logged_block(label, told) in line]
        held[number] = told_section(label, f"https://discord.test/{number}", told)
    heading = "⚠️ **Image notices**\n"
    return heading + "\n".join(held[number].removeprefix(heading) for number in sorted(held))


def forecast_picture(number: int, phase: int) -> str:
    """The name of the forecast of *phase* (0 a mystery round's notice) of Pro's round *number*,
    as the image module names it."""
    called = "the mystery round notice" if phase == 0 else f"phase {phase}"
    return f"round {number} in **Pro**, {called}"


def call_picture(number: int) -> str:
    """The name of the check-in call of season 3's Pro round *number*, as the image module names
    it."""
    return f"check-in call of round {number} in Season 3 **Pro**"


def drawn_with_a_notice(league: Any, monkeypatch: Any) -> None:
    """Every forecast and check-in call of the season league's Pro is drawn with `TRACK_NOTICE`,
    under its own name (`forecast_picture`, `call_picture`). No picture is handed back, so each is
    posted as text, which changes nothing of what its notices tell."""
    from unittest.mock import AsyncMock

    from leaguebot.framework.models.change import NoticeBlock

    def _drawn(label: str) -> tuple[None, tuple[Any, ...]]:
        return None, (NoticeBlock(logged_block(label, TRACK_NOTICE)),)

    # The season league gives Pro's round n the id 210 + n.
    monkeypatch.setattr(league.bot.image_drawing, "attach_forecast", AsyncMock(
        side_effect=lambda round_id, phase, **_kwargs: _drawn(
            forecast_picture(round_id % 10, phase))
    ))
    monkeypatch.setattr(league.bot.image_drawing, "attach_check_in_call", AsyncMock(
        side_effect=lambda **asked: _drawn(call_picture(asked["round_number"]))
    ))


def not_posted(label: str, *, why: str | None = None, text: str, line: int | None = None) -> Any:
    """The picture *label*, never posted, as a job tells the queue of it beside what its other
    pictures said (`DrawnKept.missed`).

    *why* is why it could not be drawn, in finished words, or None where it was drawn and Discord
    did not take it. *text* is what became of the text standing in for it: "sent", "refused",
    "unconfirmed" (the connection dropped, or Discord did not answer, as it was sent), "next" (a
    further try posts it), "redrawn" (none is to be tried, and a further try draws the picture
    again) or "none" (no text ever stands for it). A text "sent" by a job whose save then fails
    is the queue's to tell as one that could not be recorded. *line* is the index, among the
    lines kept with it, of the one saying that it was posted as text."""
    from leaguebot.framework.models.change import PictureMissed, TextOutcome

    return PictureMissed(label=label, why=why, text=TextOutcome(text), line=line)
