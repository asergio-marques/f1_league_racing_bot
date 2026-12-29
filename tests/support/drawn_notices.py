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
