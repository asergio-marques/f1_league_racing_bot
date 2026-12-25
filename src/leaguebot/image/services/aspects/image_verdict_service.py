"""image_verdict_service.py — resolve one verdict and project it onto its template.

The seventh image type, and the module's simplest: one decision, upon one driver, at one
round. It declares **no collection at all** — no ordinal, no capacity, no floor — which only
the weather mystery notice had reached before it (Constitution XIV.10, v4.8.0).

One template serves the three kinds of verdict. A post-race penalty, an appeal and an
attendance sanction the bot enforced itself differ in the value of three fields and in no
*field*, so they are one image type and one slot rather than siblings.

Pure: no Discord, no database, no rasteriser. Everything that touches those lives in
``image_verdict_post``.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from leaguebot.image.models.image_catalogues import (
    DIVISION_LOGO_ASSET,
    DIVISION_LOGO_FIELD,
    catalogue_for,
)
from leaguebot.image.utils.svg_document import FieldIndex
from leaguebot.image.utils.svg_fill import FillSpec
from leaguebot.image.utils.country_data import country_for_nationality
from leaguebot.utils.messages import USER_MENTION
from leaguebot.image.models.verdict_kind import VerdictKind

TEMPLATE_KEY = "verdicts_template"


#: The stage each kind draws. Fixed text, and the graphic's own — the textual announcement
#: carries no stage at all, the penalty and appeal messages being identical in wording. A
#: graphic may name what kind of posting it is (XIV.7, v4.8.0): that is a self-description
#: and not a datum about its subject, and a picture read away from the channel that carried
#: it holds only what is drawn upon it.
STAGE_LABELS: dict[VerdictKind, str] = {
    VerdictKind.PENALTY: "Post-Race Penalty",
    VerdictKind.APPEAL: "Appeal",
    VerdictKind.ATTENDANCE_SANCTION: "Attendance Sanction",
}


#: What the card's footer names, by kind: a penalty and an appeal are the stewards' verdict,
#: an attendance sanction the bot enforced itself is not (#731). Title case, since the converter
#: draws a text in the casing it carries and a template wanting capitals types them itself.
KIND_LABELS: dict[VerdictKind, str] = {
    VerdictKind.PENALTY: "Stewards' Verdict",
    VerdictKind.APPEAL: "Stewards' Verdict",
    VerdictKind.ATTENDANCE_SANCTION: "Attendance Sanction",
}

#: What a sanction's session line reads. The sanction was enforced against no session but
#: concerns the round as a whole, so the line says so; it names the scope, never the kind (#731).
SANCTION_SESSION_LABEL = "Round"


def stage_label(kind: VerdictKind) -> str:
    return STAGE_LABELS[kind]


# ── A mention standing inside a value (XIV.16, v4.8.0) ────────────────────

#: A user mention, `<@123>` or `<@!123>`, optionally followed by the parenthesised name the
#: textual announcement appends after it. The shared form (#362). A role mention addresses no
#: driver and is not read as one: a steward's text refuses it since #204, and read as a person
#: it cost a member lookup that could only fail and then drew the role's id.
_MENTION = re.compile(rf"{USER_MENTION}(\s*\(([^)]*)\))?")


def mention_ids(*values: str | None) -> list[str]:
    """Every id mentioned across *values*, in the order it first appears.

    `resolve_mentions` is synchronous and the name of a driver is read asynchronously, so the
    ids a text mentions are collected before anything is substituted, resolved together, and
    handed back as a plain lookup. One read serves however many mentions a steward wrote.

    Deduplicated across all of *values* at once: a driver named in both the description and
    the justification is read for once, not twice.
    """
    seen: list[str] = []
    for value in values:
        if not value:
            continue
        for match in _MENTION.finditer(value):
            if match.group(1) not in seen:
                seen.append(match.group(1))
    return seen


def resolve_mentions(value: str | None, resolver: Callable[[str], str]) -> str:
    """Replace every Discord mention in *value* with the name it addresses.

    A mention a person wrote **into** free text is part of what was written, not markup the
    text path applied afterwards, so it is resolved in place and the text around it drawn as
    written. The graphic mentions nobody; the message it rides on carries the mention, which
    is the one place a reader can act on it.

    Where the mention is followed by its own name in brackets — the shape the attendance
    module composes, ``<@123> (Ada Lovelace)`` — the bracketed copy is dropped rather than
    drawn twice. A bracket holding anything else is left alone.
    """
    if not value:
        return ""

    def _replace(match: re.Match[str]) -> str:
        name = resolver(match.group(1))
        bracketed = match.group(3)
        if bracketed is not None and bracketed.strip() == name.strip():
            return name
        return name + (match.group(2) or "")

    return _MENTION.sub(_replace, value)


# ── The drawing ───────────────────────────────────────────────────────────


@dataclass(frozen=True)
class VerdictDrawing:
    """One verdict, resolved. Built from the database, or fabricated for a test render."""

    kind: VerdictKind
    division_name: str
    round_number: int | str
    driver_name: str
    penalty: str
    description: str
    justification: str

    season_number: int | str | None = None
    division_tier: int | str | None = None
    race_name: str | None = None

    #: None for an attendance sanction, which pertains to no session at all.
    session_name: str | None = None

    #: None for an attendance sanction, which names no team.
    team_name: str | None = None

    #: The datum a flag is resolved from — the nationality, never a path.
    driver_nationality: str | None = None

    #: The datum a badge is resolved from: the team's shorthand, where ``team_name`` is its full
    #: name (#381). The drawn name stands in where None.
    team_slug_source: str | None = None

    #: False where the league switched nationality collection off at its source. The
    #: removal is then exactly what the league asked for and raises no notice (XIV.4).
    nationality_collected: bool = True

    @property
    def template_key(self) -> str:
        return TEMPLATE_KEY

    @property
    def stage(self) -> str:
        return STAGE_LABELS[self.kind]

    @property
    def kind_label(self) -> str:
        return KIND_LABELS[self.kind]

    @property
    def names_a_session(self) -> bool:
        return self.kind is not VerdictKind.ATTENDANCE_SANCTION

    @property
    def session_line(self) -> str | None:
        """The session line's value: the session named, or the round for a sanction."""
        return self.session_name if self.names_a_session else SANCTION_SESSION_LABEL

    @property
    def names_a_team(self) -> bool:
        return self.kind is not VerdictKind.ATTENDANCE_SANCTION

    @property
    def team_datum(self) -> str | None:
        return self.team_slug_source or self.team_name


def suppressed_flag_fields(drawing: VerdictDrawing) -> set[str]:
    """The flag field, where its absence is one the league configured (XIV.4).

    A league that switched nationality collection off draws no flag and is told nothing;
    reporting a setting back to the person who chose it, on every verdict, would bury the
    notices that mean something. A league that *does* collect nationality and holds none
    for this driver has an ordinary emptied optional field, and is told.
    """
    if drawing.nationality_collected:
        return set()
    # Every driver's flag goes when the switch is off, including one who stated a
    # nationality before it was turned off — so every one of those removals is configured,
    # and none of them is reported.
    return {"driver_flag"}


def suppressed_team_fields(drawing: VerdictDrawing) -> set[str]:
    """The team image, where the kind of verdict names no team at all.

    Nothing has degraded: an attendance sanction has no team, and the graphic draws exactly
    that. This is the determined-empty of XIV.3 rather than a value that went missing.
    """
    if drawing.names_a_team:
        return set()
    return {"team_image"}


# ── The fill spec ─────────────────────────────────────────────────────────


def build_fill_spec(
    drawing: VerdictDrawing,
    root,
    *,
    asset_directories: Mapping[str, Path] | None = None,
) -> FillSpec:
    """Project *drawing* onto *root*.

    Every field is independent of the data, so nothing here can fail for a reason the
    template alone would not have shown: there is no collection to count, no capacity to
    measure against and no floor to fall below.
    """
    catalogue = catalogue_for(TEMPLATE_KEY)
    declared = FieldIndex(root).declared()

    text: dict[str, str] = {}
    empty: list[str] = []
    empty_quietly: list[str] = []
    remove: list[str] = []
    image_data: dict[str, tuple[str, str]] = {}

    def place(field_id: str, value: object | None, *, quiet: bool = False) -> None:
        """Fill a declared field, or empty it where the value does not apply.

        A field the template does not declare is skipped entirely: an optional field absent
        from the template is not a failure, and a mandatory one absent is Layer 2's to
        report, not this function's.
        """
        if field_id not in declared:
            return
        if value is None or str(value) == "":
            (empty_quietly if quiet else empty).append(field_id)
            return
        text[field_id] = str(value)

    # The heading.
    place("season_number", drawing.season_number)
    place("division_name", drawing.division_name)

    # The division's logo, where a league's own template declares the slot (2026-09-02).
    if DIVISION_LOGO_FIELD in declared:
        image_data[DIVISION_LOGO_FIELD] = (DIVISION_LOGO_ASSET, drawing.division_name)
    place("division_tier", drawing.division_tier)
    place("round_number", drawing.round_number)
    place("race_name", drawing.race_name)

    # The fields the kinds are told apart by. A sanction was enforced against no session but
    # concerns the round as a whole, so its session line reads "Round"; the label
    # "Attendance Sanction" stands on the stage and on verdict_kind (#731).
    place("session_name", drawing.session_line, quiet=True)
    place("verdict_stage", drawing.stage)
    place("verdict_kind", drawing.kind_label)

    # The driver, and the flag that identifies them.
    place("driver_name", drawing.driver_name)
    if "driver_flag" in declared:
        # The switch is read **first**. A driver who stated a nationality before the league
        # turned collection off still holds one, and drawing from the value alone would put
        # a flag on their verdict and none on the next driver's.
        if not drawing.nationality_collected:
            remove.append("driver_flag")
        elif drawing.driver_nationality:
            image_data["driver_flag"] = ("flag", country_for_nationality(drawing.driver_nationality) or "")
        else:
            # The league collects a nationality and holds none for this driver: reported.
            empty.append("driver_flag")

    # The team, which an attendance sanction does not have.
    place("team_name", drawing.team_name if drawing.names_a_team else None, quiet=True)
    if "team_image" in declared:
        if drawing.names_a_team and drawing.team_datum:
            image_data["team_image"] = ("team", str(drawing.team_datum))
        else:
            remove.append("team_image")

    # The decision itself.
    place("penalty", drawing.penalty)
    place("description", drawing.description)
    place("justification", drawing.justification)

    return FillSpec(
        root=root,
        image_type=TEMPLATE_KEY,
        text=text,
        empty=empty,
        empty_quietly=empty_quietly,
        remove=remove,
        image_data=image_data,
        asset_directories=dict(asset_directories or {}),
        catalogue=catalogue,
    )
