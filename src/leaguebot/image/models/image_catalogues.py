"""Field catalogues — one per image type (`docs/design/image_module.md`, "The template model").

A catalogue is the authoritative list of the field names an image type's render addresses,
split by the operation each receives and classified **mandatory** or **optional**
[IMG-TPL-024]. It is a code constant, not configuration: it describes what an image type *is*,
and a league cannot vary it.

**Every image type's catalogue is declared here**, one for each of the sixteen templates. A
type with none (a catalogue is an empty `FieldCatalogue()` until one is declared) is what the
rest of the module is built to tolerate:

* the mandatory-field check at all three verification moments passes vacuously;
* validity Layer 2 *skips* rather than passes, so a template is never reported as checked
  more deeply than it was [IMG-REP-034];
* the division-capacity guard finds no capacity and admits every division.

Declaring one entry is the whole of what a later image-type session must do to bring all
four to life for that type. Nothing else changes: no cog, no command signature, no report
renderer (`docs/design/image_module.md`, "The template model").
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from typing import Iterable, Mapping

from leaguebot.image.models.image_constants import TEMPLATE_COLUMNS, template_words
from leaguebot.image.models.image_module import DrawingRefused


class CapacityError(DrawingRefused):
    """A template's repeating collection cannot be counted.

    Raised for the two shapes [IMG-TPL-038] and [IMG-TPL-039] forbid: no member at all, and a gap in
    the numbering. Both are fatal wherever they are met — at the moment a template is named,
    at season review, and before a render — so the same exception serves all three.
    """


#: A run of digits standing as a member's ordinal: straight after an underscore, and followed
#: by what the counting pattern ``^{stem}_{prefix}_(\d+)(?:_.*)?$`` allows after it — nothing,
#: or an underscore and the rest of the name. The same shape, read from the other side.
_ORDINAL_RUN = re.compile(r"(?<=_)(\d+)(?=(?:_.*)?$)")


class DeclaredNames(frozenset[str]):
    """The names a template declares, with every member ordinal filed under what precedes it.

    Issue #164. Counting the members of a nested collection means finding every
    ``{stem}_{prefix}_<n>`` among the declared names. Done by scanning, that is one pass over
    every name for every containing member — rows times names, and rows times rounds times
    names on the constructors grid — which is quadratic in a template leagues are invited to
    enlarge. Built once, this answers each count with a lookup: ``row_3_round_7_driver_2_name``
    files 3 under ``row_``, 7 under ``row_3_round_`` and 2 under ``row_3_round_7_driver_``.

    A memo of the scan was the remedy first proposed, and does not work: each member asks
    about a different stem, so it never hits within an enumeration, and across enumerations
    it would hash thousands of names per lookup and go stale when a template is edited.

    The per-member loops build one and hand it down. Nothing on the way down may rewrap it in
    a plain ``set`` — that silently restores the scan, once per member, and
    ``test_a_template_s_names_are_indexed_once_per_enumeration`` exists to catch it. A caller
    counting once may pass a plain set: building the index costs several scans, so
    :meth:`NestedSpec.declared_capacity` scans those instead.
    """

    def __init__(self, names: Iterable[str] = ()) -> None:
        heads: dict[str, set[int]] = {}
        for name in self:
            for match in _ORDINAL_RUN.finditer(name):
                heads.setdefault(name[: match.start()], set()).add(int(match.group(1)))
        self._heads = heads

    @classmethod
    def of(cls, names: Iterable[str]) -> DeclaredNames:
        """*names* as they are where already indexed, and indexed otherwise."""
        return names if isinstance(names, DeclaredNames) else cls(names)

    def ordinals_after(self, head: str) -> set[int]:
        """Every ordinal declared straight after *head* — ``row_3_round_`` → ``{1, …, 24}``.

        A copy, so no caller can change what a later count reads.
        """
        return set(self._heads.get(head, ()))


@dataclass(frozen=True)
class RowSpec:
    """A repeating collection drawn against a number of slots [IMG-TPL-041].

    Expressed as prefix + capacity + field suffixes, never as an enumerated list of
    ``row_1_position, row_2_position, …`` [IMG-TPL-037].

    **Capacity has two sources.** Where the slot count is a property of the image type,
    it is the integer declared here. Where it is a property of the *template* — the
    calendar, whose rounds a league draws to suit its own season — ``capacity`` is None
    and the count is read from the file being checked or filled. Either way
    the capacity is declared and matched [IMG-TPL-041], the declaration simply saying *how to
    count* rather than *what the number is*.
    """

    #: ``row`` for a table's rows, ``round`` for a calendar's rounds, ``session`` for a
    #: forecast's sessions. Named for the thing it repeats [IMG-TPL-037].
    prefix: str = "row"

    #: Slots the template provides, or None to count what the template declares. Data
    #: exceeding it is a problem, not a truncation.
    capacity: int | None = 0

    #: The least a template filling this **slot** must declare [IMG-WEA-009 to 012],
    #: fixed by the template slot.
    #:
    #: Set alongside ``capacity=None``: the count still comes from the template, and this
    #: constrains it from below. It exists because the other two readings cannot express a
    #: floor. A fixed ``capacity`` makes over-declaration *fatal*, which would forbid a
    #: template author drawing a fifth block as chrome; a bare ``None`` admits a template
    #: too small to draw a round the league has already scheduled.
    #:
    #: The number is a constant of the **game**, not of the league — a round of the sprint
    #: format holds four sessions and its longest allows three weather slots, whoever is
    #: playing — which is what makes it declarable with no division in view, and what lets
    #: the command naming a template refuse on it [IMG-TPL-014].
    #:
    #: ``capacity=<int>`` together with a ``minimum`` is **not admitted**: a fixed capacity
    #: is already both bounds.
    minimum: int | None = None

    #: The per-row field suffixes, from which ``<prefix>_<x>_<field>`` is built.
    fields: frozenset[str] = frozenset()

    #: Those of ``fields`` without which a row cannot be drawn.
    mandatory_fields: frozenset[str] = frozenset()

    #: Those of ``fields`` the template must declare but which receive **no value** —
    #: geometry the render reads rather than text it writes. A calendar's
    #: ``vertical_crop_point`` is one [IMG-TPL-028]: a mandatory field is fatal when absent
    #: *or* when its value cannot be determined, and the second half cannot apply to a
    #: field that never carries a value. Without this distinction every crop point would
    #: be reported undeterminable on every render.
    valueless_fields: frozenset[str] = frozenset()

    #: Per-member field suffix -> asset class, naming the configured directory it
    #: resolves in [IMG-ART-005]. ``{"image": "track"}`` for a calendar's round image.
    assets: dict[str, str] = field(default_factory=dict)

    #: Image field suffixes whose **absent datum** draws the class's ``fallback.svg``, and
    #: raises **no** notice for it [IMG-ART-016]. The fallback stands for the absence
    #: itself rather than for a file that should have existed, so nothing has degraded and
    #: there is nothing to report. Where the class carries no fallback the declaration is
    #: inert and the field is removed — an absent datum is never fatal for want of a file.
    #:
    #: Declared per **field**, never per class: one class serves fields that answer absence
    #: differently. A qualifying entry with no tyre recorded draws the tyre fallback; a
    #: configured seat no driver occupies must draw no portrait and no flag at all.
    fallback_when_absent: frozenset[str] = frozenset()

    #: The collection repeating **inside** each member of this one, if any [IMG-TPL-046].
    #: A standings grid's rounds hang here: :class:`NestedSpec` already takes its parent's
    #: id as a ``stem``, so ``row_3`` is a stem like any other and
    #: ``row_3_round_7_feature_race_result`` follows without a second id rule.
    nested: NestedSpec | None = None

    #: Where True, a template declaring **no** member of this collection is not faulty, and
    #: every field of it — and of anything nested inside it — is skipped [IMG-TPL-044]. A
    #: field this spec classifies mandatory then binds only on the members a template *does*
    #: declare. The standings results grid is the case: a template drawing no round draws a
    #: classification alone and owes no ``round_<z>_number``.
    #:
    #: This is the *scope* of a classification narrowing, not a third classification.
    optional_unit: bool = False

    @property
    def is_derived(self) -> bool:
        """True where the slot count comes from the template rather than from here."""
        return self.capacity is None

    def row_id(self, index: int) -> str:
        """The id of row *index* — ``row_3``. Indexed from 1, unpadded [IMG-TPL-038,
        IMG-TPL-039]."""
        return f"{self.prefix}_{index}"

    def field_id(self, index: int, suffix: str) -> str:
        """The id of one field of one row — ``row_3_points``."""
        return f"{self.prefix}_{index}_{suffix}"

    def group_id(self, index: int) -> str:
        """The id of a row's removable group — ``row_3_group`` [IMG-TPL-035]."""
        return f"{self.prefix}_{index}_group"

    def declared_capacity(self, root) -> int:
        """Count the members *root* declares, requiring contiguity from 1.

        Reads through :class:`FieldIndex`, so a member addressed by a layer label counts
        exactly as one addressed by an ``@id`` [IMG-TPL-018 to 020] — a league manager sets the
        label and never sees the identifier their editor generated.

        Declaring none raises, unless this collection is an :attr:`optional_unit`, in which
        case none is a legitimate answer and the count is nought.

        Where a :attr:`minimum` is declared, declaring fewer than it also raises
        [IMG-WEA-012]. The same :class:`CapacityError` carries it, so it refuses
        at all three verification moments through the path the other two faults already take.
        """
        from leaguebot.image.utils.svg_document import FieldIndex

        pattern = re.compile(rf"^{re.escape(self.prefix)}_(\d+)(?:_.*)?$")
        ordinals: set[int] = set()
        for name in FieldIndex(root).declared():
            match = pattern.match(name)
            if match is not None:
                ordinals.add(int(match.group(1)))

        if not ordinals:
            if self.optional_unit:
                return 0
            raise CapacityError(
                f"the template declares no `{self.prefix}` at all — it must declare at "
                f"least one, numbered from 1"
            )

        highest = max(ordinals)
        missing = sorted(set(range(1, highest + 1)) - ordinals)
        if missing:
            shown = ", ".join(str(n) for n in missing[:8])
            if len(missing) > 8:
                shown += f", and {len(missing) - 8} more"
            raise CapacityError(
                f"the numbering of `{self.prefix}` has a gap: it runs to {highest} but "
                f"declares no {self.prefix} {shown}. Numbering must be contiguous from 1."
            )

        if self.minimum is not None and highest < self.minimum:
            raise CapacityError(
                f"the template declares {highest} `{self.prefix}` "
                f"{'member' if highest == 1 else 'members'} but this slot requires at least "
                f"{self.minimum}. Declaring more than {self.minimum} is fine — the surplus is "
                f"removed when the data do not fill it."
            )

        # The nest's own floor and numbering, per member. This has to be raised from here
        # rather than left to id enumeration: ``NestedSpec.ids_under`` answers an uncountable
        # nest with the empty set — deliberately, a fault being no business of enumeration —
        # so a nest declaring too few members would otherwise contribute *nothing* and read as
        # a template with no mandatory slot fields at all, which is silence where a
        # refusal is owed [IMG-WEA-012].
        # Confined to a nest that declares a floor — the one the template slot fixes. Every
        # other nest keeps the behaviour it had: a fault there is left to id enumeration and
        # to the checks that already report it, and widening that is not this feature's to do.
        if self.nested is not None and self.nested.minimum is not None:
            declared = DeclaredNames(FieldIndex(root).declared())
            for index in range(1, highest + 1):
                # Raises on the nest's own floor and on a gap in its numbering. The call is
                # made for that effect: the answer is discarded, and only the raise matters.
                self.nested.declared_capacity(self.row_id(index), declared)
        return highest

    def capacity_for(self, root=None) -> int | None:
        """The slot count: the fixed one, or what *root* declares. None if unknowable."""
        if not self.is_derived:
            return self.capacity
        if root is None:
            return None
        return self.declared_capacity(root)

    def _nested_ids(self, root, *, mandatory_only: bool) -> set[str]:
        """Every id contributed by the collection nested inside each member.

        Empty where this collection nests nothing, and empty where no *root* is in view —
        the nest's own capacity is counted from the template, so with no template there is
        nothing to count and nought is the honest answer, as it is for a derived capacity.
        """
        if self.nested is None or root is None:
            return set()

        from leaguebot.image.utils.svg_document import FieldIndex

        # Indexed once for every member below, rather than scanned once per member (#164).
        declared = DeclaredNames(FieldIndex(root).declared())
        capacity = self.capacity_for(root) or 0
        ids: set[str] = set()
        for index in range(1, capacity + 1):
            ids |= self.nested.ids_under(
                self.row_id(index), declared, mandatory_only=mandatory_only
            )
        return ids

    def all_field_ids(self, root=None) -> set[str]:
        """Every per-row field id across the capacity, nested collections included."""
        capacity = self.capacity_for(root) or 0
        ids = {
            self.field_id(index, suffix)
            for index in range(1, capacity + 1)
            for suffix in self.fields
        }
        return ids | self._nested_ids(root, mandatory_only=False)

    def mandatory_field_ids(self, root=None) -> set[str]:
        """Every per-row field id a row cannot be drawn without, nests included."""
        capacity = self.capacity_for(root) or 0
        ids = {
            self.field_id(index, suffix)
            for index in range(1, capacity + 1)
            for suffix in self.mandatory_fields
        }
        return ids | self._nested_ids(root, mandatory_only=True)

    def valueless_field_ids(self, root=None) -> set[str]:
        """Every per-row field id that must be present but receives no value.

        Includes the nest's own valueless ids — a weather slot's ``group`` hangs off the
        session that contains it, and is as much a container as the session's own group.
        """
        capacity = self.capacity_for(root) or 0
        ids = {
            self.field_id(index, suffix)
            for index in range(1, capacity + 1)
            for suffix in self.valueless_fields
        }
        if self.nested is None or root is None or not self.nested.valueless_fields:
            return ids

        from leaguebot.image.utils.svg_document import FieldIndex

        declared = DeclaredNames(FieldIndex(root).declared())
        for index in range(1, capacity + 1):
            stem = self.row_id(index)
            try:
                count = self.nested.declared_capacity(stem, declared)
            except CapacityError:
                continue
            ids |= self.nested.valueless_ids_under(stem, count)
        return ids


@dataclass(frozen=True)
class NestedSpec:
    """A collection inside a member of another, discriminated by an ordinal [IMG-TPL-046].

    ``team_<x>_driver_<y>_name`` is one: the seats of a team. The parent supplies the
    stem — ``team_golf_gp`` or ``reserve`` — and this supplies ``_driver_<y>_<field>``.

    **Capacity has two sources**, as :class:`RowSpec`'s has. The seats of a team are fixed
    by the *data* (a team's configured seat count); the seats of a reserve team are fixed
    by the *template*, no configuration bounding them. ``capacity`` is None either way and
    the parent decides which reading applies, because only the parent knows whether a
    binding can supply the number.
    """

    #: ``driver`` for the seats of a team.
    prefix: str = "driver"

    #: Fixed slot count, or None to take it from the data or the template.
    capacity: int | None = None

    #: The least a template filling this slot must declare **under each containing member**,
    #: fixed by the template slot [IMG-WEA-009 to 012]. Mirrors
    #: :attr:`RowSpec.minimum`, and carries the same reasoning: a phase 3 weather template of
    #: the sprint slot must declare three slots for every session it declares, three being the
    #: greatest any session of a sprint round allows.
    minimum: int | None = None

    #: Per-member field suffixes.
    fields: frozenset[str] = frozenset()

    #: Those of ``fields`` without which a member cannot be drawn.
    mandatory_fields: frozenset[str] = frozenset()

    #: Those of ``fields`` the template must declare but which receive **no value** —
    #: mirrors :attr:`RowSpec.valueless_fields` for a nested collection. A weather slot's
    #: ``group`` is the case [IMG-TPL-028]: a mandatory field is fatal when absent *or* when its
    #: value cannot be determined, and the second half cannot apply to a container the render
    #: either leaves alone or removes whole. Without this every drawn slot group would be
    #: reported undeterminable on every render.
    valueless_fields: frozenset[str] = frozenset()

    #: Where True, ``mandatory_fields`` binds member **1 only** and every member beyond it
    #: is optional [IMG-LIN-006]: a classification varying by member, declared by a rule
    #: rather than an enumeration. The reserve block is the case: the template must
    #: declare the block at all without being obliged to declare a fixed number of it.
    first_member_mandatory_only: bool = False

    #: Field suffix → asset class.
    assets: dict[str, str] = field(default_factory=dict)

    #: A third level, hanging off each member of this one [IMG-TPL-046]. The cars of a
    #: round of a constructors grid are here: the round nest's member id ``row_3_round_7``
    #: is the stem this one builds ``row_3_round_7_driver_2_name`` from.
    nested: NestedSpec | None = None

    #: Where True, a template declaring no member of this collection is not faulty and its
    #: fields are skipped [IMG-TPL-044]. Mirrors :attr:`RowSpec.optional_unit`.
    optional_unit: bool = False

    #: Where True, the configured value bounding this collection belongs to the **containing
    #: member** rather than to the graphic — the seats of the team on *this* row, not a
    #: number that could be right for every row [IMG-TPL-046].
    #:
    #: One template draws every containing member, so no declared count can satisfy them
    #: all: the members a template declares are a **ceiling**, those beyond the containing
    #: member's configured value are trimmed for that member alone and report nothing, and
    #: the fatal test is against the data actually drawn. The count is read from the
    #: configuration at each check and is never frozen here, which is why :attr:`capacity`
    #: stays None.
    capacity_per_member: bool = False

    def ids_under(
        self,
        stem: str,
        declared: Iterable[str],
        *,
        mandatory_only: bool = False,
        count: int | None = None,
    ) -> set[str]:
        """Every id this collection and its own nests contribute beneath *stem*.

        *count* overrides the count taken from the template, for a capacity the data fix.
        A gap in the numbering yields the empty set rather than raising: the gap is a fault
        the structural check reports in its own words, and enumerating ids is not the place
        to discover it.

        *declared* is indexed here where it is not already, and handed down as it is — see
        :class:`DeclaredNames` for why it must never be rewrapped on the way.
        """
        declared = DeclaredNames.of(declared)
        if count is None:
            try:
                count = self.declared_capacity(stem, declared)
            except CapacityError:
                return set()

        suffixes = self.mandatory_fields if mandatory_only else self.fields
        ids: set[str] = set()
        for index in range(1, count + 1):
            if mandatory_only and self.first_member_mandatory_only and index > 1:
                continue
            ids.update(self.field_id(stem, index, suffix) for suffix in suffixes)
            if self.nested is not None:
                ids |= self.nested.ids_under(
                    self.member_id(stem, index), declared, mandatory_only=mandatory_only
                )
        return ids

    def member_id(self, stem: str, index: int) -> str:
        """``team_golf_gp_driver_2`` — the member itself."""
        return f"{stem}_{self.prefix}_{index}"

    def field_id(self, stem: str, index: int, suffix: str) -> str:
        """``team_golf_gp_driver_2_name`` — one field of one member."""
        return f"{stem}_{self.prefix}_{index}_{suffix}"

    def group_id(self, stem: str, index: int) -> str:
        """``team_golf_gp_driver_2_group`` [IMG-TPL-035]."""
        return f"{stem}_{self.prefix}_{index}_group"

    def mandatory_ids(self, stem: str, count: int) -> set[str]:
        """Every mandatory field id across *count* members of this nest."""
        ids: set[str] = set()
        for index in range(1, count + 1):
            if self.first_member_mandatory_only and index > 1:
                continue
            ids.update(self.field_id(stem, index, suffix) for suffix in self.mandatory_fields)
        return ids

    def all_ids(self, stem: str, count: int) -> set[str]:
        """Every field id, mandatory or optional, across *count* members."""
        return {
            self.field_id(stem, index, suffix)
            for index in range(1, count + 1)
            for suffix in self.fields
        }

    def valueless_ids_under(self, stem: str, count: int) -> set[str]:
        """Every id across *count* members that must be present but carries no value."""
        return {
            self.field_id(stem, index, suffix)
            for index in range(1, count + 1)
            for suffix in self.valueless_fields
        }

    def declared_capacity(self, stem: str, declared: Iterable[str]) -> int:
        """Count the members *declared* holds under *stem*, requiring contiguity from 1.

        Used for the reserve block, whose slot count the template alone fixes. A gap is a
        fault of the template [IMG-TPL-038, IMG-TPL-039] and is fatal wherever it is met, so the
        same :class:`CapacityError` serves all three verification moments.

        Where a :attr:`minimum` is declared, declaring fewer than it under a member that
        declares **any** also raises [IMG-WEA-012]. A member
        declaring none of the nest at all is left to the caller, which is what lets a session
        the template does not declare stay silent rather than reporting a missing floor.
        """
        head = f"{stem}_{self.prefix}_"
        if isinstance(declared, DeclaredNames):
            ordinals = declared.ordinals_after(head)
        else:
            # Counted once, so scanned rather than indexed; the prefix test spares the
            # pattern every name that cannot match it (#164).
            pattern = re.compile(rf"^{re.escape(head)}(\d+)(?:_.*)?$")
            ordinals = {
                int(match.group(1))
                for match in (
                    pattern.match(name) for name in declared if name.startswith(head)
                )
                if match is not None
            }
        if not ordinals:
            return 0

        highest = max(ordinals)
        missing = sorted(set(range(1, highest + 1)) - ordinals)
        if missing:
            shown = ", ".join(str(n) for n in missing[:8])
            if len(missing) > 8:
                shown += f", and {len(missing) - 8} more"
            raise CapacityError(
                f"the numbering of `{stem}_{self.prefix}` has a gap: it runs to {highest} "
                f"but declares no {self.prefix} {shown}. Numbering must be contiguous "
                f"from 1."
            )

        if self.minimum is not None and highest < self.minimum:
            raise CapacityError(
                f"`{stem}` declares {highest} `{self.prefix}` "
                f"{'member' if highest == 1 else 'members'} but this slot requires at least "
                f"{self.minimum} for every {stem.rsplit('_', 1)[0] or 'member'} it declares. "
                f"Declaring more than {self.minimum} is fine — the surplus is removed when "
                f"the data do not fill it."
            )
        return highest


@dataclass(frozen=True)
class SingletonSpec:
    """A collection of exactly one member, named, bearing no discriminator [IMG-TPL-040].

    The lineup's reserve block. Its name is **reserved**: no member of a sibling
    collection may normalise to it, which is why ``reserve`` is refused as a team name at
    the command that would set it [COR-TEA-021].

    Its ``_group`` is **optional**, and the block with it. Every division holds a reserve
    team, but not every league wants one on its lineup sheet: declaring the block is how a
    template asks for it to be drawn, and a template declaring no slots draws no reserves
    and reports nothing. Where the block *is* declared it still leaves whole when the
    division fields nobody to put in it.

    The cost of letting a template omit the block on purpose is that one omitting it by
    mistake loses its reserves in silence. That is the trade accepted here: the block was
    mandatory until this rule so that the mistake could be caught, and the price of
    catching it was refusing the deliberate case outright.
    """

    #: ``reserve``.
    name: str = "reserve"

    fields: frozenset[str] = frozenset()
    mandatory_fields: frozenset[str] = frozenset()

    #: Field suffix → asset class.
    assets: dict[str, str] = field(default_factory=dict)

    #: The reserve seats. Their count is fixed by the **template**: a division's reserve
    #: population varies over a season and cannot be known when the template is drawn.
    nested: NestedSpec | None = None

    def field_id(self, suffix: str) -> str:
        """``reserve_name``."""
        return f"{self.name}_{suffix}"

    def group_id(self) -> str:
        """``reserve_group``."""
        return f"{self.name}_group"

    def declared_capacity(self, declared: Iterable[str]) -> int:
        """The reserve slot count the template declares, contiguous from 1."""
        if self.nested is None:
            return 0
        return self.nested.declared_capacity(self.name, declared)


RESERVE_KEY = "reserve"

#: The whole-graphic field a league's own template may declare to draw its division's logo,
#: and the asset class it resolves in (2026-09-02).
DIVISION_LOGO_FIELD = "division_logo"
DIVISION_LOGO_ASSET = "division_logo"


@dataclass(frozen=True)
class FieldCatalogue:
    """What one image type addresses, and how each field is classified."""

    #: Absent from the template, or undeterminable at generation → a problem.
    mandatory: frozenset[str] = frozenset()

    #: Absent → fine. Undeterminable → emptied, or its ``_group`` removed.
    optional: frozenset[str] = frozenset()

    #: Image field name → asset class, naming the configured directory it resolves in.
    assets: dict[str, str] = field(default_factory=dict)

    #: The repeating collection this type draws, if any — ordinal-discriminated.
    rows: RowSpec | None = None

    #: A **second** top-level ordinal collection, where this type draws a grid. The round
    #: headings of a standings graphic are here [IMG-TPL-035].
    #:
    #: Separate from :attr:`rows` because the two are counted against different data — rows
    #: against the classification, columns against the division's calendar — and diverge
    #: independently and in opposite directions. A column's *cells* are not here: a cell
    #: belongs to its row and its column both and a node has one parent, so cells hang off
    #: ``rows.nested`` and this carries the chrome alone.
    columns: RowSpec | None = None

    #: The single named member this type draws, if any [IMG-TPL-040].
    singleton: SingletonSpec | None = None

    @property
    def is_empty(self) -> bool:
        """True while this type has no generation specification.

        Layer 2 asks this to decide whether it applies at all. An empty catalogue must be
        *skipped*, never passed: passing would report a depth nothing was checked to.
        """
        return (
            not self.mandatory
            and not self.optional
            and self.rows is None
            and self.columns is None
            and self.singleton is None
        )

    @staticmethod
    def _declared(root) -> set[str]:
        from leaguebot.image.utils.svg_document import FieldIndex

        return set(FieldIndex(root).declared())

    def all_mandatory_ids(self, root=None) -> set[str]:
        """Mandatory singular fields, plus every mandatory per-member field.

        *root* is needed wherever a capacity is counted from the template, which
        is everywhere: no collection of any type is fixed by the data, so the file
        alone answers what a template must declare. The ``binding`` this once took was the
        lineup's team list, and there is no longer anything for it to bind.
        """
        ids = set(self.mandatory)
        if self.rows is not None:
            ids |= self.rows.mandatory_field_ids(root)
        if self.columns is not None:
            ids |= self.columns.mandatory_field_ids(root)

        if self.singleton is not None:
            ids.update(
                self.singleton.field_id(suffix)
                for suffix in self.singleton.mandatory_fields
            )
            # The reserve block's own seats are counted from the template, so they are
            # checkable with no division in view, and the command naming a template can
            # refuse it for them.
            #
            # Counted, and no longer floored at one: a template declaring no slots
            # declares no reserve block, and demanding `reserve_driver_1_name` of it would
            # refuse the very file a league authors when it wants no reserves drawn. What
            # a naming command still rejects on is a block half-declared — a gap in the
            # numbering, or a slot declared without its name.
            if self.singleton.nested is not None and root is not None:
                count = self.singleton.declared_capacity(self._declared(root))
                ids |= self.singleton.nested.mandatory_ids(self.singleton.name, count)

        return ids

    def all_known_ids(self, root=None) -> set[str]:
        """Every field name this type may address, mandatory or optional."""
        ids = set(self.mandatory) | set(self.optional)
        if self.rows is not None:
            ids |= self.rows.all_field_ids(root)
        if self.columns is not None:
            ids |= self.columns.all_field_ids(root)

        if self.singleton is not None:
            ids.update(
                self.singleton.field_id(suffix) for suffix in self.singleton.fields
            )
            if self.singleton.nested is not None and root is not None:
                count = self.singleton.declared_capacity(self._declared(root))
                ids |= self.singleton.nested.all_ids(self.singleton.name, count)

        return ids

    def capacity(self, root=None) -> int | None:
        """The capacity of this type's **top-level** collection.

        The calendar's rounds, a classification's rows, a lineup's team blocks.

        None where this type draws no such list, and None where the count is derived but
        no *root* is supplied — unknown rather than nought.

        **This is not the reserve block.** The lineup once declared no ``rows``
        and this method fell through to :meth:`singleton_capacity`, which made it *look*
        like the accessor for the reserve seats. Giving the team collection its ordinal
        :class:`RowSpec` took that fall-through away. Read the reserve through
        :meth:`singleton_capacity` and never through this: a template of eleven team blocks
        and six reserve slots would seem to have room for eleven reserves.
        """
        if self.rows is not None:
            return self.rows.capacity_for(root)
        return None

    def singleton_capacity(self, root=None) -> int | None:
        """The slot count of the collection nested inside this type's singleton member.

        The lineup's reserve seats, and nothing else at present. Counted from the template
        alone: a division's reserve population varies over a season and cannot be known
        when the file is drawn [IMG-TPL-041].

        None where this type declares no such nest, and None where no *root* is supplied.
        """
        if self.singleton is None or self.singleton.nested is None:
            return None
        if root is None:
            return None
        return self.singleton.declared_capacity(self._declared(root))

    def column_capacity(self, root=None) -> int | None:
        """The capacity of the **second** top-level collection — a grid's columns.

        Kept apart from :meth:`capacity`, which feeds the overflow guard counting the rows
        of a classification. A standings grid's columns are counted against the division's
        calendar instead, so conflating the two would refuse a driver placement because a
        template drew few rounds, and would still miss the round that actually overflows it.

        None where this type draws no columns, and None where the count is derived but no
        *root* is supplied — unknown rather than nought.
        """
        if self.columns is None:
            return None
        return self.columns.capacity_for(root)

    def valueless_ids(self, root=None) -> set[str]:
        """Field names the template must declare but the render never fills.

        Two kinds. A calendar's ``vertical_crop_point`` is geometry the render *reads*.
        A **mandatory group** — the lineup's ``reserve_group`` — is a container the render
        either leaves alone or removes whole; it never carries text. A
        mandatory field is fatal when absent *or* when its value cannot be determined, and
        the second half cannot apply to a field that never carries a value [IMG-TPL-028]. Without
        this every reserve block would be reported undeterminable on every render.
        """
        ids = self.rows.valueless_field_ids(root) if self.rows is not None else set()
        if self.columns is not None:
            ids |= self.columns.valueless_field_ids(root)

        if self.singleton is not None and "group" in self.singleton.mandatory_fields:
            ids.add(self.singleton.group_id())

        return ids

    def draws_fallback_when_absent(self, field_id: str) -> bool:
        """Whether an **absent datum** on *field_id* draws its class's fallback quietly.

        Declared per field by :attr:`RowSpec.fallback_when_absent` [IMG-ART-016]. False
        for every field of every type that declares none, which leaves the absent datum
        removed where the field is optional and fatal where it is mandatory [IMG-TPL-024,
        IMG-TPL-025].
        """
        if self.rows is None or not self.rows.fallback_when_absent:
            return False
        match = re.match(rf"^{re.escape(self.rows.prefix)}_\d+_(.*)$", field_id)
        return match is not None and match.group(1) in self.rows.fallback_when_absent

    def asset_class_for(self, field_id: str) -> str | None:
        """The asset class of *field_id*, whole-graphic field or per-member alike."""
        direct = self.assets.get(field_id)
        if direct is not None:
            return direct

        # Each ordinal collection is tried and **fallen through** rather than returned from,
        # because one id may match a prefix without belonging to that level: a grid's
        # `row_1_round_2_feature_race_result` matches the row pattern with a suffix the row
        # knows nothing about, and belongs to the nest below it.
        for spec in (self.rows, self.columns):
            if spec is None:
                continue
            found = self._ordinal_asset(spec, field_id)
            if found is not None:
                return found

        if self.singleton is not None:
            found = self._singleton_asset(field_id)
            if found is not None:
                return found

        return None

    @staticmethod
    def _ordinal_asset(spec: RowSpec, field_id: str) -> str | None:
        """The asset class *field_id* takes from *spec* or from a collection nested in it.

        Descends the nest chain so a grid's deeper levels can carry assets of their own. The
        standings grid carries none — its cells are text — but the shape has to be right
        before an image type needs it, and returning None rather than short-circuiting is
        what lets the caller try the next collection.
        """
        match = re.match(rf"^{re.escape(spec.prefix)}_\d+_(.*)$", field_id)
        if match is None:
            return None
        remainder = match.group(1)
        if spec.assets:
            found = spec.assets.get(remainder)
            if found is not None:
                return found

        nest = spec.nested
        while nest is not None:
            nested_match = re.match(
                rf"^{re.escape(nest.prefix)}_\d+_(.*)$", remainder
            )
            if nested_match is None:
                return None
            remainder = nested_match.group(1)
            if nest.assets:
                found = nest.assets.get(remainder)
                if found is not None:
                    return found
            nest = nest.nested
        return None

    def _singleton_asset(self, field_id: str) -> str | None:
        spec = self.singleton
        assert spec is not None
        if spec.nested is not None and spec.nested.assets:
            match = re.match(
                rf"^{re.escape(spec.name)}_{re.escape(spec.nested.prefix)}_\d+_(.*)$",
                field_id,
            )
            if match is not None:
                return spec.nested.assets.get(match.group(1))
        if spec.assets:
            match = re.match(rf"^{re.escape(spec.name)}_(.*)$", field_id)
            if match is not None:
                return spec.assets.get(match.group(1))
        return None


def _with_division_logo(catalogue: FieldCatalogue) -> FieldCatalogue:
    """Admit an optional division-logo slot to *catalogue*, and return it.

    Applied to all sixteen rather than to the handful whose graphics seem to want one:
    which aspects carry a logo is a league's choice, expressed by which of their own
    templates declare the slot. Nothing the bot ships declares it.

    Written once and wrapped around each constructor, rather than two more keywords in
    sixteen calls. Sixteen is sixteen chances to miss one, and a catalogue quietly lacking
    the field would not fail -- it would leave that one image type drawing no logo with
    nothing said, which is exactly what this class is least able to report (see
    `BLANK_FALLBACK_ASSET_CLASSES`). It wraps the call rather than rewriting the registry
    afterwards so that the name and the registry entry stay the same object.

    **Optional, and only ever optional.** A template declaring no such id is not faulty, and
    each builder guards on what its template declares, so a league that wants no logo simply
    does not draw the slot and never meets the class at all.
    """
    return replace(
        catalogue,
        optional=catalogue.optional | {DIVISION_LOGO_FIELD},
        assets={**catalogue.assets, DIVISION_LOGO_FIELD: DIVISION_LOGO_ASSET},
    )


#: The calendar's catalogue — the first image type to be specified.
#:
#: Its rounds are a **template-derived** collection: a league draws as many as its season
#: runs, so the capacity is counted from the file rather than declared here [IMG-TPL-041]. Its
#: fields are those of [IMG-CAL-003].
#:
#: The three mystery-round literals are not in this catalogue: "Mystery Grand Prix" and the rest
#: are *values*, and a catalogue classifies fields. They live with `image_constants`, the
#: calendar resolving them in ``image/services/aspects/image_calendar_service.py``.
CALENDAR_CATALOGUE = _with_division_logo(FieldCatalogue(
    mandatory=frozenset({"division_name"}),
    optional=frozenset({"season_number", "division_tier"}),
    rows=RowSpec(
        prefix="round",
        capacity=None,
        fields=frozenset(
            {
                "group",
                # The two classes a round may be pictured by. Both optional: a template
                # declares either, both, or neither, and chooses per round [IMG-ART-038].
                "flag",
                "image",
                "number",
                "country_name",
                "race_name",
                "track_name",
                "format",
                "date",
                "time",
                "vertical_crop_point",
                # The overlay a cancelled round is drawn under (#175). Mandatory, so every
                # calendar can show a round called off; valueless, being chrome the render
                # keeps for a cancelled round and removes for every other, never text.
                "cancelled",
            }
        ),
        mandatory_fields=frozenset(
            {
                "number",
                "country_name",
                "race_name",
                "date",
                "vertical_crop_point",
                "cancelled",
            }
        ),
        valueless_fields=frozenset({"vertical_crop_point", "cancelled"}),
        assets={"flag": "flag", "image": "track"},
    ),
))


#: The crop point and the footer band, which every image type drawn as a **list of rows** may
#: declare [IMG-TPL-053 to 055, 059] so that a division of twenty drivers is not drawn on a
#: canvas built for fifty.
#:
#: **Optional, deliberately.** A league's own template authored before the crop existed declares
#: neither and must go on rendering at full height; making the crop point mandatory would invalidate
#: every one of them at the moment it was named. The calendar is the exception and keeps its own
#: mandatory crop point [IMG-TPL-055]: it has always required one, so no template of it exists
#: that does not declare one.
#:
#: The crop point is `valueless` for the same reason the calendar's is — geometry the render
#: reads, never text it writes — so it can never be
#: reported as a value that could not be determined [IMG-TPL-028].
_ROW_CROP_FIELD = "vertical_crop_point"

#: The footer band is a whole-graphic field, not a per-row one: there is one of it.
FOOTER_GROUP_FIELD = "footer_group"


#: The lineup's catalogue. It was once the one image type whose fields were named after a
#: league's own data; it names none now, and one shipped file serves every league.
#:
#: Two collections:
#:
#: * **teams** — an ordinal collection, capacity counted from the *template*, with the
#:   **seats** nested inside each block as a ceiling bounded by that team's configuration;
#: * **reserve** — a singleton a template may leave out, its seats fixed by the *template*.
#:
#: The reserve team's display name ("Reserve") and the driver-name resolution chain are
#: **values**, not fields, and live with the resolution in
#: ``image/services/aspects/image_lineup_service.py``. The fields are those of [IMG-LIN-006].
LINEUP_CATALOGUE = _with_division_logo(FieldCatalogue(
    mandatory=frozenset({"division_name"}),
    optional=frozenset({"season_number", "division_tier", FOOTER_GROUP_FIELD}),
    # Ordinal. The team collection was once **keyed** by the normalised team name,
    # which made this the one template of the module authored against a league's own data:
    # no shipped file could draw a league whose teams it did not know, and every division
    # of a season was forced into one composition to keep a single file serving them all.
    # `team_<x>` is a place in the layout; which team fills it is resolved from the
    # division at generation, in the order [IMG-LIN-008] gives, and recorded nowhere.
    rows=RowSpec(
        prefix="team",
        # Counted from the template, contiguous from 1. The division is measured against
        # it, and a division fielding fewer blocks than the file declares is ordinary.
        capacity=None,
        fields=frozenset({"name", "image", "group", _ROW_CROP_FIELD}),
        mandatory_fields=frozenset({"name"}),
        valueless_fields=frozenset({_ROW_CROP_FIELD}),
        assets={"image": "team"},
        nested=NestedSpec(
            prefix="driver",
            capacity=None,
            # A **ceiling**, exactly as the constructors grid's cars are
            # [IMG-TPL-046]. Teams differ in size and one template draws every block, so
            # slots beyond a team's configured seats are trimmed for that block alone and
            # report nothing. The fatal test is against the drivers actually seated.
            capacity_per_member=True,
            fields=frozenset({"name", "flag", "image", "group"}),
            mandatory_fields=frozenset({"name"}),
            assets={"flag": "flag", "image": "driver"},
        ),
    ),
    singleton=SingletonSpec(
        name=RESERVE_KEY,
        fields=frozenset({"name", "image", "group"}),
        # Nothing is mandatory: a lineup template need not declare the reserve block at
        # all, and one that declares no slots simply draws no reserves. Where the block is
        # declared, its *name* remains chrome the author may omit.
        mandatory_fields=frozenset(),
        assets={"image": "team"},
        nested=NestedSpec(
            prefix="driver",
            capacity=None,
            fields=frozenset({"name", "flag", "image", "group"}),
            mandatory_fields=frozenset({"name"}),
            # Seat 1 mandatory, every seat beyond it optional [IMG-LIN-006].
            first_member_mandatory_only=True,
            assets={"flag": "flag", "image": "driver"},
        ),
    ),
))



#: What both results templates address, whatever the session they draw. Declared once and
#: composed into each of the two catalogues below [IMG-TPL-010]: siblings may share the
#: declaration of their common part and must remain separately addressable.
_RESULTS_MANDATORY = frozenset(
    {"division_name", "round_number", "race_name", "session_name", "result_status"}
)
_RESULTS_OPTIONAL = frozenset(
    {
        "season_number",
        FOOTER_GROUP_FIELD,
        "division_tier",
        # Column groups [IMG-TPL-035]: each wraps the heading of a sanction column and no
        # cell of any row, and leaves while that phase stands open.
        "postrace_penalty_group",
        "appeal_penalty_group",
    }
)

#: The row fields both kinds of results graphic carry.
_RESULTS_ROW_FIELDS = frozenset(
    {
        "group",
        "position",
        "driver_name",
        "driver_flag",
        "team_name",
        "team_image",
        "postrace_penalty",
        "appeal_penalty",
        "points",
    }
)
_RESULTS_ROW_MANDATORY = frozenset(
    {
        # The group is mandatory and valueless: the template must provide the row, and the
        # render either fills it or removes it whole.
        "group",
        "position",
        "driver_name",
        "team_name",
        "team_image",
        "postrace_penalty",
        "appeal_penalty",
        "points",
    }
)
_RESULTS_ROW_ASSETS = {"driver_flag": "flag", "team_image": "team"}


#: The qualifying results catalogue — the third image type to be specified, and the first
#: whose aspect is drawn by two templates rather than one.
#:
#: Its rows are a **template-derived** collection, as the calendar's rounds are: a league
#: draws as many as its grid needs, so the capacity is counted from the file [IMG-TPL-041]. The
#: row's ordinal *is* the finishing position drawn upon it, and the position field is filled
#: from that ordinal with no reconciliation attempted [IMG-RES-010, IMG-TPL-052].
#:
#: Its fields are those of [IMG-RES-004] and [IMG-RES-005].
RESULTS_QUALIFYING_CATALOGUE = _with_division_logo(FieldCatalogue(
    mandatory=_RESULTS_MANDATORY,
    optional=_RESULTS_OPTIONAL,
    rows=RowSpec(
        prefix="row",
        capacity=None,
        fields=_RESULTS_ROW_FIELDS | {"tyre", "best_lap", "gap", _ROW_CROP_FIELD},
        mandatory_fields=_RESULTS_ROW_MANDATORY | {"best_lap", "gap"},
        valueless_fields=frozenset({"group", _ROW_CROP_FIELD}),
        assets={**_RESULTS_ROW_ASSETS, "tyre": "tyre"},
        # A tyre is a value the submission of a session need not carry, so its absence is a
        # state worth depicting rather than a gap worth reporting [IMG-ART-016, IMG-RES-022].
        fallback_when_absent=frozenset({"tyre"}),
    ),
))


#: The race results catalogue. Identical to its qualifying sibling but for the columns of its
#: rows, and for the fastest-lap block — a **block group** [IMG-TPL-035] wrapping fields that
#: stand or fall together, removed when the session has no fastest lap.
#:
#: ``row_<x>_fastest_lap`` is the module's only data-driven recolour. A recolour does not
#: consume the field: it is filled as any other [IMG-TPL-029].
RESULTS_RACE_CATALOGUE = _with_division_logo(FieldCatalogue(
    mandatory=_RESULTS_MANDATORY,
    optional=_RESULTS_OPTIONAL
    | {
        "fastest_lap_group",
        # The marking's legend, removed with the plate above. Its own group because it is
        # drawn in the footer band the crop carries up [IMG-TPL-053 to 055, 059].
        "fastest_lap_legend_group",
        "fastest_lap_driver_name",
        "fastest_lap_time",
    },
    rows=RowSpec(
        prefix="row",
        capacity=None,
        fields=_RESULTS_ROW_FIELDS
        | {"time", "fastest_lap", "ingame_penalty", _ROW_CROP_FIELD},
        mandatory_fields=_RESULTS_ROW_MANDATORY
        | {"time", "fastest_lap", "ingame_penalty"},
        valueless_fields=frozenset({"group", _ROW_CROP_FIELD}),
        assets=dict(_RESULTS_ROW_ASSETS),
    ),
))


#: The heading fields both standings championships share. The lifecycle label is drawn on
#: the graphic, so a picture forwarded away from its message still says which phase it stands
#: after; it is kept as message text only in the text form, where no picture is drawn.
#:
#: **``classification_label`` replaced ``round_number``.** A season publishes its standings on
#: three occasions — approved, after each round, completed — and they differ only in this
#: phrase. It is one addressable field rather than the word ``ROUND`` drawn as chrome beside a
#: numeral, because chrome carries no id and so could only ever say the middle of the three.
#: See :class:`leaguebot.core.models.classification_occasion.ClassificationOccasion`, which composes it.
_STANDINGS_MANDATORY = frozenset(
    {"division_name", "classification_label", "result_status"}
)

#: The optional headings, each with the group that may wrap it. A declared
#: ``<field>_group`` leaves whole wherever the field would be emptied, so that the label
#: and plate standing around a value go with it [IMG-TPL-033]; declaring the groups here is what
#: lets the utility reach them. Every shipped template carries both.
_STANDINGS_OPTIONAL = frozenset(
    {
        "season_number",
        FOOTER_GROUP_FIELD,
        "season_number_group",
        "division_tier",
        "division_tier_group",
        "race_name",
        "race_name_group",
    }
)

#: The row fields both championships share. The drivers row adds the driver's name and flag;
#: neither is a field of the constructors row, and declaring one there is a sibling fault.
_STANDINGS_ROW_FIELDS = frozenset(
    {
        "group",
        "position",
        "team_name",
        "team_image",
        "points",
        "gap_to_leader",
        "previous_position",
        "position_change_group",
        "position_change",
        "position_change_marker",
    }
)
_STANDINGS_ROW_MANDATORY = frozenset(
    {"group", "position", "team_name", "team_image", "points"}
)
_STANDINGS_ROW_ASSETS = {
    "team_image": "team",
    "position_change_marker": "marker",
}

#: The four session cells a round of the grid may carry, on a driver's row directly and on a
#: constructor's car. Every one is optional: a template draws the sessions it has room for.
_STANDINGS_CELL_FIELDS = frozenset(
    {
        "sprint_qualifying_result",
        "sprint_race_result",
        "feature_qualifying_result",
        "feature_race_result",
    }
)

#: The highlight layers a cell may carry beneath its text: a **background** taking the podium
#: or points colour, and a **fastest-lap overlay** that may stand over it. Optional, and
#: independently so — a template opts in per cell and per kind by declaring the field and a
#: matching ``.highlight_*`` rule, and one declaring neither renders as it always did.
#:
#: **Asset fields**, of the closed-set `marker` class. The chip is artwork rather
#: than a colour: a stylesheet can only ever wash the whole cell, where a file can draw a plate,
#: a corner mark, or whatever else a league wants of it. The five data — `p1`, `p2`, `p3`,
#: `points`, `fastest_lap` — are the module's own vocabulary, so a league missing one is given
#: the bot's own file rather than a generic fallback [IMG-ART-010, IMG-ART-014].
#:
#: Their slots **stretch** rather than hold one aspect [IMG-ART-022, IMG-ART-023]: a cell is 52 x 22
#: on the drivers grid and 52 x 18 on the constructors one, and no single ratio serves two row
#: bands.
#:
#: A **qualifying mark** is not a background and is not drawn behind the raised glyph, which
#: shares one auto-laid text chunk with the race result and has no fixed position of its own.
#: It is a corner of the *race* cell's box — the corner nearest the raised figure — which is
#: what made qualifying highlightable at all once the marks became artwork rather than colours.
_STANDINGS_CELL_HIGHLIGHTS = frozenset(
    {
        "sprint_qualifying_mark",
        "sprint_race_background",
        "sprint_race_fastest_lap",
        "feature_qualifying_mark",
        "feature_race_background",
        "feature_race_fastest_lap",
    }
)

#: Every highlight field draws the one class; which chip is drawn is the datum, not the class.
_STANDINGS_CELL_HIGHLIGHT_ASSETS = {
    suffix: "marker" for suffix in _STANDINGS_CELL_HIGHLIGHTS
}

#: The round headings, shared by both standings championships **and by the attendance
#: sheet**. An **optional unit** [IMG-TPL-044]: a template declaring no round draws its
#: classification or its totals alone and owes no field here, while one declaring any round
#: owes that round its number — the image standing in addition to the number and never in
#: its place.
#:
#: The image is the round's **country flag** and never a circuit map. A round stands
#: here as a column heading, at a size no circuit outline survives, and a
#: track-class field is drawn on the calendar and the check-in graphic alone [IMG-ART-038].
#:
#: The three types that draw a round grid head it identically, with the same fields and a group
#: that holds no cell of any row [IMG-TPL-035]. One function so that a change to the heading
#: cannot reach one type and miss another.
#: The point at which a sheet is cut when the division runs fewer rounds than the template
#: draws columns for (2026-09-02). Geometry the render *reads*, never text it writes, so it
#: is valueless — the same classification ``vertical_crop_point`` carries on a row.
_COLUMN_CROP_FIELD = "horizontal_crop_point"


def _round_heading_columns() -> RowSpec:
    """The heading every round grid draws over a round's column.

    ``cancelled`` is the overlay a round recorded as cancelled is veiled by, as on the
    calendar, but **optional** here: a grid template drawing none is valid and draws a
    cancelled round as it always has. Valueless, since it is kept or removed and never
    written to.
    """
    return RowSpec(
        prefix="round",
        capacity=None,
        optional_unit=True,
        fields=frozenset({"group", "number", "flag", _COLUMN_CROP_FIELD, "cancelled"}),
        mandatory_fields=frozenset({"number"}),
        valueless_fields=frozenset({"group", _COLUMN_CROP_FIELD, "cancelled"}),
        assets={"flag": "flag"},
    )


#: The driver standings catalogue — the fourth image type to be specified, and the first to
#: draw a **grid**: its fields are addressed on two ordinals at once, the row and the round.
#:
#: A cell belongs to its row and to its round both, and a node of an SVG file has one parent,
#: so the cells hang off the row (``rows.nested``) and the headings stand at top level
#: (``columns``) carrying chrome alone. Removing a round therefore reaches two id families,
#: not one [IMG-STA-049].
#:
#: Its fields are those of [IMG-STA-003] and [IMG-STA-004].
STANDINGS_DRIVERS_CATALOGUE = _with_division_logo(FieldCatalogue(
    mandatory=_STANDINGS_MANDATORY,
    optional=_STANDINGS_OPTIONAL,
    columns=_round_heading_columns(),
    rows=RowSpec(
        prefix="row",
        capacity=None,
        fields=_STANDINGS_ROW_FIELDS | {"driver_name", "driver_flag", _ROW_CROP_FIELD},
        mandatory_fields=_STANDINGS_ROW_MANDATORY | {"driver_name"},
        valueless_fields=frozenset(
            {"group", "position_change_group", _ROW_CROP_FIELD}
        ),
        assets={**_STANDINGS_ROW_ASSETS, "driver_flag": "flag"},
        # A driver holding no seat has no team: the badge draws the team folder's fallback,
        # beside the word `Unseated`, and no notice follows [IMG-ART-016, IMG-STA-014].
        fallback_when_absent=frozenset({"team_image"}),
        nested=NestedSpec(
            prefix="round",
            capacity=None,
            optional_unit=True,
            fields=_STANDINGS_CELL_FIELDS | _STANDINGS_CELL_HIGHLIGHTS | {"group"},
            mandatory_fields=frozenset(),
            # The group was already valueless in fact and unclassified in the spec, this
            # nest declaring no valueless field at all. Naming it costs nothing and
            # `RowSpec.valueless_field_ids` consults the nest only where the set is
            # non-empty. The highlight fields are **not** valueless: they carry an asset.
            valueless_fields=frozenset({"group"}),
            assets=dict(_STANDINGS_CELL_HIGHLIGHT_ASSETS),
        ),
    ),
))


#: The constructor standings catalogue. Its row carries no driver name and no flag, and its
#: grid reaches a **third** level: the cells of a round stand for the team's cars one by one.
#:
#: That third level is the first collection whose data-fixed capacity varies by containing
#: member [IMG-TPL-046] — the seats configured for the team on *this* row. One template
#: draws every row, so the cars it declares are a ceiling rather than a count.
STANDINGS_CONSTRUCTORS_CATALOGUE = _with_division_logo(FieldCatalogue(
    mandatory=_STANDINGS_MANDATORY,
    optional=_STANDINGS_OPTIONAL,
    columns=_round_heading_columns(),
    rows=RowSpec(
        prefix="row",
        capacity=None,
        fields=_STANDINGS_ROW_FIELDS | {_ROW_CROP_FIELD},
        mandatory_fields=_STANDINGS_ROW_MANDATORY,
        valueless_fields=frozenset(
            {"group", "position_change_group", _ROW_CROP_FIELD}
        ),
        assets=dict(_STANDINGS_ROW_ASSETS),
        nested=NestedSpec(
            prefix="round",
            capacity=None,
            optional_unit=True,
            # The round level of a constructors grid carries no field of its own, not even
            # a `row_<x>_round_<z>_group` [IMG-STA-005], the cars below it being what a
            # round of a team's row actually holds.
            fields=frozenset(),
            mandatory_fields=frozenset(),
            nested=NestedSpec(
                prefix="driver",
                capacity=None,
                capacity_per_member=True,
                fields=(
                    _STANDINGS_CELL_FIELDS
                    | _STANDINGS_CELL_HIGHLIGHTS
                    | {"group", "name"}
                ),
                mandatory_fields=frozenset(),
                valueless_fields=frozenset({"group"}),
                assets=dict(_STANDINGS_CELL_HIGHLIGHT_ASSETS),
            ),
        ),
    ),
))


#: The attendance sheet's heading fields. It names the occasion of the season it stands at —
#: the opening grid, a round it stands after, or the season's final record — and carries no
#: lifecycle label, an attendance record having no phases to stand between.
#:
#: ``classification_label`` replaced ``round_number`` for the reason given above
#: ``_STANDINGS_MANDATORY``, and the two sheets share the field so that a division's standings
#: and its attendance record cannot describe the same moment differently.
_ATTENDANCE_MANDATORY = frozenset({"division_name", "classification_label"})

#: The optional headings, each with the group that may wrap it, plus the **block group**
#: [IMG-TPL-035] wrapping the point limit. A block group is named for the block and not for a field,
#: so ``limit_group`` is a catalogue entry in its own right where ``season_number_group`` is
#: the ordinary ``<field>_group`` form; both are declared here so the utility can reach them.
#:
#: **One limit, and its label is a field**. A league can only have one:
#: `/attendance config autoreserve` and `/attendance config autosack` refuse each other, so a
#: sheet declaring a block for each would always draw one and delete the other, leaving a hole
#: beside the survivor. One block draws whichever is live, and it can only say which that is
#: because ``limit_label`` is filled rather than painted on as chrome.
#:
#: A sheet with neither functionality on is a **configured absence** [IMG-ATT-015]: the group leaves
#: whole, and no notice is raised for a setting the league chose itself.
_ATTENDANCE_OPTIONAL = frozenset(
    {
        "season_number",
        FOOTER_GROUP_FIELD,
        "season_number_group",
        "division_tier",
        "division_tier_group",
        "race_name",
        "race_name_group",
        "limit_group",
        "limit_label",
        "limit_value",
    }
)


#: The attendance sheet — the fifth image type to be specified, and the second to draw a grid.
#:
#: Its shape is the drivers standings' with the movement columns removed: rows against the
#: drivers, a round collection at top level carrying the headings, and a cell per round hanging
#: off each **row** ([IMG-TPL-035]: a cell belongs to its row and its column both, and a node of an
#: SVG file has one parent). Removing a round therefore reaches two id families, not one.
#:
#: Its row ordinal is a **place in the layout and not a datum** [IMG-TPL-052, IMG-ATT-007]: the
#: sheet is a record and not a classification, two drivers level on totals stand level, and no
#: position is drawn. This is why the row carries no ``position`` field where the standings row
#: does.
#:
#: The rows carry a **floor**: a division holding no driver has no sheet to draw
#: [IMG-TPL-051, IMG-ATT-020]. The floor is raised by ``image_attendance_service.resolve_drawing``
#: against the concrete data, as the calendar's is — a statement about the data and not about the
#: template.
#:
#: Its fields are those of [IMG-ATT-003].
ATTENDANCE_CATALOGUE = _with_division_logo(FieldCatalogue(
    mandatory=_ATTENDANCE_MANDATORY,
    optional=_ATTENDANCE_OPTIONAL,
    columns=_round_heading_columns(),
    rows=RowSpec(
        prefix="row",
        capacity=None,
        fields=frozenset(
            {
                "group",
                "driver_name",
                "driver_flag",
                "team_name",
                "team_image",
                "points",
                "points_background",
                "sanction",
                _ROW_CROP_FIELD,
            }
        ),
        mandatory_fields=frozenset({"group", "driver_name", "points"}),
        valueless_fields=frozenset({"group", _ROW_CROP_FIELD}),
        # ``points_background`` is the mark drawn beneath the total, warning that a driver is
        # closing on the limit that costs them their seat. Of the `marker` class, shared with
        # the standings result chips and the position-change arrows; its slot stretches to the
        # cell and says so with ``preserveAspectRatio="none"``, which is what exempts it from
        # the class's 1:1 aspect.
        assets={
            "driver_flag": "flag",
            "team_image": "team",
            "points_background": "marker",
        },
        # A driver holding no seat has no team: the badge draws the team folder's fallback,
        # beside the word `Unseated`, and no notice follows [IMG-ART-016, IMG-ATT-009].
        fallback_when_absent=frozenset({"team_image"}),
        nested=NestedSpec(
            prefix="round",
            capacity=None,
            optional_unit=True,
            fields=frozenset({"points"}),
            mandatory_fields=frozenset(),
        ),
    ),
))


#: The check-in call's heading fields. The grand prix name is **mandatory** here where it is
#: optional on the sheet: a call announces one round and is meaningless without naming it,
#: while a sheet is a record of a season that happens to stand after one.
_RSVP_MANDATORY = frozenset(
    {
        "division_name",
        "round_number",
        "race_name",
        "round_format",
        "round_date",
        "round_time",
    }
)

#: The optional headings. ``race_name_group`` is here though its field is mandatory: a
#: group may wrap a field of either classification [IMG-TPL-033], and declaring it is what lets the
#: utility reach it.
_RSVP_OPTIONAL = frozenset(
    {
        "season_number",
        "season_number_group",
        "division_tier",
        "division_tier_group",
        "race_name_group",
        "track_name",
        "track_name_group",
        "country_name",
        "country_name_group",
        "track_flag",
        "track_flag_group",
        "track_image",
        "track_image_group",
        "deadline_date",
        "deadline_time",
    }
)


#: The check-in call graphic — the first **static** graphic of the module [IMG-PST-004].
#:
#: It is generated once, at the moment the call is posted, and never again while that call
#: stands, save where the zone or a format changes [ATT-CAL-071]: the message carries three buttons
#: armed against it and cannot be reposted, so the embed is edited in place on every press and the
#: attachment rides through untouched.
#:
#: **What is absent here is the substance of that declaration.** There is no driver name, no
#: team, no RSVP status, no attendance point and no roster — everything a button press alters
#: lives in the embed, which is edited, and stays off the picture, which is not. Adding any
#: field whose value can change while the call stands is an amendment of the static
#: declaration and **not** a catalogue edit; nothing in the module can detect the breach, and
#: the result is a stale picture under a current message that reports nothing.
#:
#: Its fields are those of [IMG-CHK-003].
RSVP_CATALOGUE = _with_division_logo(FieldCatalogue(
    mandatory=_RSVP_MANDATORY,
    optional=_RSVP_OPTIONAL,
    assets={"track_flag": "flag", "track_image": "track"},
    rows=RowSpec(
        prefix="session",
        capacity=None,
        optional_unit=True,
        fields=frozenset({"group", "name"}),
        mandatory_fields=frozenset({"group", "name"}),
        valueless_fields=frozenset({"group"}),
    ),
))


# ── Weather ───────────────────────────────────────────────────────────────
#
# Six templates serve one aspect — the module's most divided. Three phases, two round-format
# variants for each of phases 2 and 3, and a notice for a kind of round that runs no phase at
# all.


def _weather_floors(formats: tuple[str, ...]) -> tuple[int, int]:
    """(sessions, slots) — the greatest *formats* can demand, for a template slot's floor.

    The floor is fixed by the **template slot** [IMG-WEA-009 to 012], and the number is a constant
    of the game rather than of the league: a round of the sprint format holds four sessions and
    its longest session allows three weather slots, whoever is playing.

    Derived from the weather module's own constants at import, never written as literals — a
    figure copied here would be a second thing to keep true.
    """
    from leaguebot.core.models.round import RoundFormat
    from leaguebot.core.models.session import MAX_SLOTS, SESSIONS_BY_FORMAT

    sessions = 0
    slots = 0
    for name in formats:
        types = SESSIONS_BY_FORMAT[RoundFormat(name)]
        sessions = max(sessions, len(types))
        for session_type in types:
            slots = max(slots, MAX_SLOTS[session_type])
    return sessions, slots


#: The sprint slot serves rounds of the sprint format alone; the plain slot serves every other
#: format that runs a phase. A mystery round runs none and reaches neither.
_SPRINT_SESSIONS_FLOOR, _SPRINT_SLOTS_FLOOR = _weather_floors(("SPRINT",))
_PLAIN_SESSIONS_FLOOR, _PLAIN_SLOTS_FLOOR = _weather_floors(("NORMAL", "ENDURANCE"))


#: The heading fields every phase graphic carries. The mystery notice carries four of them and
#: nothing else — it announces that no forecast is coming, and has nothing else to say.
#:
#: The **grand prix name** is the mandatory one and the circuit name the optional one
#: (2026-09-01). It was the other way round, which had the forecast obliged to name the
#: tarmac and free to omit the race: the grand prix is what identifies a round to a league,
#: and a circuit that hosts two of them in a season identifies nothing on its own. The
#: check-in call and the results sheets already classified the two this way; this brings the
#: forecasts into line with them.
#:
#: A league whose weather template names the circuit and not the grand prix is refused when
#: the file is named and at season review, and must declare `race_name` to be accepted.
_WEATHER_HEADING_MANDATORY = frozenset(
    {"division_name", "phase_description", "round_number", "race_name"}
)

#: ``race_name_group`` is here though its field is mandatory: a group may wrap a
#: field of either classification [IMG-TPL-033], and declaring it is what lets the utility reach it.
_WEATHER_HEADING_OPTIONAL = frozenset(
    {
        "season_number",
        "season_number_group",
        "division_tier",
        "division_tier_group",
        "race_name_group",
        "track_name",
        "track_name_group",
        "country_name",
        "country_name_group",
        "track_flag",
        "track_flag_group",
    }
)

#: Phase 2 draws one weather type per session; phase 3 draws the sequence within it. The two
#: meanings of "slot" belong to different phases and are told apart by **this catalogue**,
#: never by parsing an id: ``session_<x>_slot_type`` is a field of the session
#: and ``session_<x>_slot_<y>_label`` a field of one of its slots.
_P2_SESSION_FIELDS = frozenset({"group", "name", "slot_type", "slot_type_icon"})
_P3_SESSION_FIELDS = frozenset(
    {"group", "name", "slot_type", "slot_type_icon", "summary"}
)


def _p2_sessions(minimum: int) -> RowSpec:
    return RowSpec(
        prefix="session",
        capacity=None,
        minimum=minimum,
        fields=_P2_SESSION_FIELDS,
        mandatory_fields=frozenset({"group", "name", "slot_type"}),
        valueless_fields=frozenset({"group"}),
        assets={"slot_type_icon": "weather"},
    )


def _p3_sessions(minimum: int, slot_minimum: int) -> RowSpec:
    return RowSpec(
        prefix="session",
        capacity=None,
        minimum=minimum,
        fields=_P3_SESSION_FIELDS,
        # The type is **optional** here: phase 3's subject is the sequence, and a template
        # may carry it without restating what phase 2 drew.
        mandatory_fields=frozenset({"group", "name"}),
        valueless_fields=frozenset({"group"}),
        assets={"slot_type_icon": "weather"},
        nested=NestedSpec(
            prefix="slot",
            capacity=None,
            minimum=slot_minimum,
            fields=frozenset({"group", "label", "icon"}),
            mandatory_fields=frozenset({"group", "label"}),
            valueless_fields=frozenset({"group"}),
            assets={"icon": "weather"},
        ),
    )


#: Phase 1 — the likelihood of rain, and the heading. It holds no session, so no floor and no
#: variant arise: one template serves every format.
WEATHER_P1_CATALOGUE = _with_division_logo(FieldCatalogue(
    mandatory=_WEATHER_HEADING_MANDATORY | {"rain_probability"},
    optional=_WEATHER_HEADING_OPTIONAL,
    assets={"track_flag": "flag"},
))

#: Phase 2 — one weather type per session. ``rain_probability`` is optional from here on: the
#: value is phase 1's, carried forward as a value the text path published in **another
#: message of the same flow** [IMG-WEA-016, WTH-PST-019].
WEATHER_P2_CATALOGUE = _with_division_logo(FieldCatalogue(
    mandatory=_WEATHER_HEADING_MANDATORY,
    optional=_WEATHER_HEADING_OPTIONAL | {"rain_probability", "rain_probability_group"},
    assets={"track_flag": "flag"},
    rows=_p2_sessions(_PLAIN_SESSIONS_FLOOR),
))

WEATHER_P2_SPRINT_CATALOGUE = _with_division_logo(FieldCatalogue(
    mandatory=_WEATHER_HEADING_MANDATORY,
    optional=_WEATHER_HEADING_OPTIONAL | {"rain_probability", "rain_probability_group"},
    assets={"track_flag": "flag"},
    rows=_p2_sessions(_SPRINT_SESSIONS_FLOOR),
))

#: Phase 3 — the sequence drawn within each session.
WEATHER_P3_CATALOGUE = _with_division_logo(FieldCatalogue(
    mandatory=_WEATHER_HEADING_MANDATORY,
    optional=_WEATHER_HEADING_OPTIONAL | {"rain_probability", "rain_probability_group"},
    assets={"track_flag": "flag"},
    rows=_p3_sessions(_PLAIN_SESSIONS_FLOOR, _PLAIN_SLOTS_FLOOR),
))

WEATHER_P3_SPRINT_CATALOGUE = _with_division_logo(FieldCatalogue(
    mandatory=_WEATHER_HEADING_MANDATORY,
    optional=_WEATHER_HEADING_OPTIONAL | {"rain_probability", "rain_probability_group"},
    assets={"track_flag": "flag"},
    rows=_p3_sessions(_SPRINT_SESSIONS_FLOOR, _SPRINT_SLOTS_FLOOR),
))

#: The notice of a round of the mystery format — the first image type in the module that
#: exists for a **kind of record** rather than for an output aspect [IMG-WEA-004, WTH-PST-024].
#:
#: Such a round conceals its track, runs no session and computes no forecast. The notice says
#: a forecast is not coming, so it shares with a forecast only the heading fields naming who
#: and when. It is not an exemption: it draws every field of its own catalogue in full.
WEATHER_MYSTERY_CATALOGUE = _with_division_logo(FieldCatalogue(
    mandatory=frozenset({"division_name", "round_number"}),
    optional=frozenset(
        {
            "season_number",
            "season_number_group",
            "division_tier",
            "division_tier_group",
        }
    ),
))


# ── Verdicts ──────────────────────────────────────────────────────────────
#
# One template serves the three kinds of verdict — a post-race penalty, an appeal, and an
# attendance sanction the bot enforced itself — the three being told apart by the text placed
# on `verdict_stage`, `session_name` and `verdict_kind`. They differ in no *field*, so they
# are one image type and one slot rather than siblings [IMG-VER-001].
#
# It declares **no collection**: one decision, upon one driver, at one round. Only
# WEATHER_MYSTERY_CATALOGUE had reached that before it, and the two arrive from opposite
# directions — the notice because it says a forecast is not coming and so has almost nothing
# to draw, the verdict because its subject is singular.
#
# `session_name` is **mandatory** and always drawn: a sanction was enforced against no session
# but concerns the round as a whole, so its line reads "Round" (#731). `session_name_group`
# stays optional under the general `_group` convention. The label "Attendance Sanction" stands
# on `verdict_stage`, and on `verdict_kind` where a template declares it.
#
# `driver_flag` raises nothing where the league left it out [IMG-ART-036, IMG-SET-060]: a league
# that switched nationality collection off draws no flag and is told nothing, while a league
# that collects it and holds none for this driver is told. The distinction is the lineup's and
# is carried, not re-derived.
_VERDICTS_MANDATORY = frozenset(
    {
        "division_name",
        "round_number",
        "session_name",
        "verdict_stage",
        "driver_name",
        "penalty",
        "description",
        "justification",
    }
)

_VERDICTS_OPTIONAL = frozenset(
    {
        "season_number",
        "season_number_group",
        "division_tier",
        "division_tier_group",
        "race_name",
        "session_name_group",
        "team_name",
        "team_name_group",
        "driver_flag",
        "team_image",
        "verdict_kind",
    }
)

VERDICTS_CATALOGUE = _with_division_logo(FieldCatalogue(
    mandatory=_VERDICTS_MANDATORY,
    optional=_VERDICTS_OPTIONAL,
    assets={"driver_flag": "flag", "team_image": "team"},
))



# ── Verdict banner ────────────────────────────────────────────────────────
#
# The header of a batch of verdicts: one graphic above the run of cards a review produced,
# naming the round the decisions below it were taken upon. It draws no verdict and knows of
# no driver — the cards do that — so it declares no collection and no singleton, and holds
# less than any other type of the module.
#
# `session_name` is **absent**, and that is the one field a reader of the verdict catalogue
# would expect to find here. One review closes on a whole round and is free to sanction a
# qualifying entry and a race entry in the same breath, so a banner naming one session would
# misname half the cards beneath it. The round is as fine as the banner may be.
#
# `race_name`, `country_name` and `track_flag` are the round's optional trio, carried from
# the forecasts unchanged: the grand prix name, the country written out, and the country
# drawn as its flag. A template is free to declare any, all or none of them — the packaged
# file declares the grand prix and the flag and declines the name, this league's file draws
# all three — and a round whose circuit matches no track record on the server determines
# every one of them to be nothing at once.
VERDICT_BANNER_CATALOGUE = _with_division_logo(FieldCatalogue(
    mandatory=frozenset({"division_name", "round_number"}),
    optional=frozenset(
        {
            "season_number",
            "season_number_group",
            "division_tier",
            "division_tier_group",
            "race_name",
            "race_name_group",
            "country_name",
            "country_name_group",
            "track_flag",
            "track_flag_group",
        }
    ),
    assets={"track_flag": "flag"},
))


#: Template column → its catalogue. Sixteen entries, one per image type; all sixteen — the
#: calendar, the lineup, the two results types, the two standings types, the two attendance
#: types, the six weather types, the verdict and its banner — are populated.
CATALOGUES: dict[str, FieldCatalogue] = {
    column: FieldCatalogue() for column in TEMPLATE_COLUMNS
}
CATALOGUES["calendar_template"] = CALENDAR_CATALOGUE
CATALOGUES["lineup_template"] = LINEUP_CATALOGUE
CATALOGUES["results_qualifying_template"] = RESULTS_QUALIFYING_CATALOGUE
CATALOGUES["results_race_template"] = RESULTS_RACE_CATALOGUE
CATALOGUES["standings_drivers_template"] = STANDINGS_DRIVERS_CATALOGUE
CATALOGUES["standings_constructors_template"] = STANDINGS_CONSTRUCTORS_CATALOGUE
CATALOGUES["attendance_template"] = ATTENDANCE_CATALOGUE
CATALOGUES["rsvp_template"] = RSVP_CATALOGUE
CATALOGUES["weather_p1_template"] = WEATHER_P1_CATALOGUE
CATALOGUES["weather_p2_template"] = WEATHER_P2_CATALOGUE
CATALOGUES["weather_p2_sprint_template"] = WEATHER_P2_SPRINT_CATALOGUE
CATALOGUES["weather_p3_template"] = WEATHER_P3_CATALOGUE
CATALOGUES["weather_p3_sprint_template"] = WEATHER_P3_SPRINT_CATALOGUE
CATALOGUES["weather_mystery_template"] = WEATHER_MYSTERY_CATALOGUE
CATALOGUES["verdicts_template"] = VERDICTS_CATALOGUE
CATALOGUES["verdict_banner_template"] = VERDICT_BANNER_CATALOGUE


def sibling_keys(template_key: str) -> list[str]:
    """The template keys that are **siblings** of *template_key* [IMG-TPL-010].

    Two image types are siblings where **either** holds:

    * they draw one **aspect** — qualifying and race results, driver and constructor
      standings, the six forecasts;
    * they are the several graphics of one **source module**, whatever they draw. The
      attendance sheet and the check-in call share not one field and are siblings all the
      same.

    Common content is what makes a swapped file *plausible*; common provenance is what makes
    it *possible*, and only the latter is the test. The fault the rule catches is a file in
    the wrong slot, and the files a league is likeliest to swap are the ones it authors in one
    sitting and configures with two adjacent commands.

    **The union matters.** Restricting the relation to the source module alone would lose
    nothing today but says the wrong thing; taking the aspect alone would leave out
    the attendance pair, which share a module and not an aspect.

    An aspect whose source module is ``None`` — the calendar and the lineup, drawn from the
    foundational concepts rather than from an optional module — contributes **no** module
    relation. Without that guard the two would become siblings of each other, which they
    are not: a calendar template declaring a lineup's field states
    nothing about a calendar.
    """
    from leaguebot.image.models.image_constants import ASPECT_SOURCE_MODULE, ASPECT_TEMPLATES

    aspect_of = {key: aspect for aspect, keys in ASPECT_TEMPLATES.items() for key in keys}
    own_aspect = aspect_of.get(template_key)
    if own_aspect is None:
        return []

    siblings: set[str] = set(ASPECT_TEMPLATES[own_aspect])

    own_module = ASPECT_SOURCE_MODULE.get(own_aspect)
    if own_module is not None:
        for aspect, keys in ASPECT_TEMPLATES.items():
            if ASPECT_SOURCE_MODULE.get(aspect) == own_module:
                siblings |= set(keys)

    siblings.discard(template_key)
    return sorted(siblings)


def _canonical(name: str) -> str:
    """An id with every all-digit segment replaced by ``#``.

    ``row_1_round_2_points`` becomes ``row_#_round_#_points``, so one ordinal-bearing id
    compares against a catalogue's declaration without the catalogue having to enumerate its
    members [IMG-TPL-037]. ``round_format`` carries no digit segment and is
    left alone, which is what keeps a top-level field from colliding with a collection whose
    prefix it happens to share.
    """
    return "_".join("#" if part.isdigit() else part for part in name.split("_"))


def _canonical_ids(catalogue: FieldCatalogue) -> set[str]:
    """Every id *catalogue* addresses, in canonical form.

    Covers the **whole** addressable surface and not the rows alone: top-level fields, the
    row collection, the column collection, and anything nested inside either. Two sibling
    catalogues may overlap in their top-level fields and share no collection at all — which is
    exactly the attendance pair — so a comparison restricted to rows would miss the fault it
    exists to catch.

    Keyed and singleton collections are deliberately omitted. Only the lineup declares them,
    and the lineup has no sibling under any relation: it is alone in its aspect and its source
    module is ``None``.
    """
    ids: set[str] = set(catalogue.mandatory) | set(catalogue.optional)

    def walk(spec, stem: str) -> None:
        if spec is None:
            return
        member = f"{stem}{spec.prefix}_#"
        ids.add(member)
        for suffix in spec.fields:
            ids.add(f"{member}_{suffix}")
        walk(getattr(spec, "nested", None), f"{member}_")

    walk(catalogue.rows, "")
    walk(catalogue.columns, "")

    # **Any** field may be wrapped in a group named for it [IMG-TPL-033], and the rule is general
    # rather than per catalogue: a template declaring `season_number` may wrap it in
    # `season_number_group` whatever type it is. Deriving the group form here rather than
    # requiring each catalogue to enumerate it is what keeps a legitimate wrapper from
    # reading as a sibling's field — the standings catalogues list their groups explicitly
    # and the results ones do not, and the shipped results templates carry them.
    ids |= {f"{name}_group" for name in set(ids)}
    return ids


def sibling_row_fields(template_key: str) -> set[str]:
    """Row field **suffixes** belonging to a sibling image type and not to this one.

    Retained for reporting and for the per-row half of the check. The whole-surface
    comparison is :func:`sibling_fields_declared`, which this no longer bounds.
    """
    own = CATALOGUES.get(template_key)
    if own is None or own.rows is None:
        return set()

    foreign: set[str] = set()
    for key in sibling_keys(template_key):
        catalogue = CATALOGUES.get(key)
        if catalogue is None or catalogue.rows is None:
            continue
        if catalogue.rows.prefix != own.rows.prefix:
            continue
        foreign |= set(catalogue.rows.fields) - set(own.rows.fields)
    return foreign


def sibling_owners(template_key: str, ids: Iterable[str]) -> list[str]:
    """The sibling template keys that claim any of *ids*, sorted.

    Lets a refusal name the file a manager has actually supplied — "these belong to the
    check-in call template" — rather than a fixed phrase [IMG-TPL-010]. A reason is to be
    distinguishable from every other layer's, and "the other kind of results template" is not
    one when the slot is an attendance sheet.
    """
    own = CATALOGUES.get(template_key)
    if own is None or own.is_empty:
        return []

    wanted = {_canonical(name) for name in ids}
    own_ids = _canonical_ids(own)

    owners: list[str] = []
    for key in sibling_keys(template_key):
        catalogue = CATALOGUES.get(key)
        if catalogue is None or catalogue.is_empty:
            continue
        if wanted & (_canonical_ids(catalogue) - own_ids):
            owners.append(key)
    return owners


def row_crop_fields(
    declared: Iterable[str], *, drawn: int, capacity: int, prefix: str = "row"
) -> dict:
    """The crop keywords for a template drawn as a list of rows [IMG-TPL-053 to 055, 059].

    Splatted into a :class:`FillSpec` by every image type whose rows a division may fill
    only partly, so the rule lives here and not once per service::

        spec = FillSpec(..., **row_crop_fields(declared, drawn=len(rows), capacity=cap))

    Three answers, and each of them can be "no":

    * ``crop`` — the crop point of the **last row the data filled**, or None where the
      template declares no such point. A template authored before the crop existed declares none,
      and renders at its full height exactly as it did.
    * ``crop_is_final`` — whether that row is also the last the *template* declares, which
      is the only case in which the crop point is expected to stand at the canvas height.
      A division drawn shorter crops higher by design and must raise nothing.
    * ``footer`` — the band beneath the rows, carried up by the crop rather than cut off.

    **A graphic with no rows at all is not cropped.** There is no ``row_0`` crop point, and
    cropping at row 1's would draw one empty row band — worse than the full canvas, and
    stating something untrue about a division that has nobody in it.
    """
    names = set(declared)
    if drawn < 1:
        return {}

    crop_id = f"{prefix}_{drawn}_{_ROW_CROP_FIELD}"
    return {
        "crop": crop_id if crop_id in names else None,
        "crop_is_final": drawn == capacity,
        "footer": FOOTER_GROUP_FIELD if FOOTER_GROUP_FIELD in names else None,
    }


def column_crop_fields(
    declared: Iterable[str], *, drawn: int, capacity: int, prefix: str = "round"
) -> dict:
    """The crop keywords for a sheet drawn as a band of round columns (2026-09-02).

    `row_crop_fields` turned on its side, and it answers the same way. A sheet built for a
    twelve-round season and drawn for a division running eight left four columns' width
    standing empty beside the eighth; this cuts it there instead.

    * ``crop_x`` — the crop point of the **last column the data filled**, or None where the
      template declares no such point. A template that declares none renders at its full
      width exactly as it did.
    * ``crop_x_is_final`` — whether that column is also the last the *template* declares,
      which is the only case in which the crop point is expected to stand at the declared
      width. A shorter season cuts further in by design and must raise nothing.

    **A sheet drawing no column at all is not cut.** A division whose rounds a template
    draws none of, or one whose template declares no column band, keeps its full width:
    there is no ``round_0`` crop point, and cutting at the first column's would leave a
    sheet with a heading and no season.
    """
    names = set(declared)
    if drawn < 1:
        return {}

    crop_id = f"{prefix}_{drawn}_{_COLUMN_CROP_FIELD}"
    return {
        "crop_x": crop_id if crop_id in names else None,
        "crop_x_is_final": drawn == capacity,
    }


def sibling_fields_declared(template_key: str, declared: Iterable[str]) -> list[str]:
    """Every id in *declared* that a **sibling** catalogue addresses and this one does not.

    A template declaring one is the wrong file in that slot, a fatal fault [IMG-TPL-010]
    detected at the moment the template is named — rendering it would draw one session's
    columns under another's headings, or a check-in call's fields on an attendance sheet.

    An id belonging to **no** catalogue is not returned and is not a fault: a hand-authored SVG
    carries identifiers on every node it holds, and only the ones a catalogue claims are
    fields.

    Returns the offending ids so a report can name them; empty where the template declares
    none, which is the ordinary case.
    """
    own = CATALOGUES.get(template_key)
    if own is None or own.is_empty:
        return []

    own_ids = _canonical_ids(own)

    foreign: set[str] = set()
    for key in sibling_keys(template_key):
        catalogue = CATALOGUES.get(key)
        if catalogue is None or catalogue.is_empty:
            continue
        foreign |= _canonical_ids(catalogue) - own_ids

    if not foreign:
        return []

    found: set[str] = {name for name in declared if _canonical(name) in foreign}
    return sorted(found)


def reserve_capacity_problem(root, would_hold: int) -> str | None:
    """Why *would_hold* reserve drivers outgrow the lineup template, or None.

    The reserve block is the only lineup collection a placement is measured against
    [COR-PLC-015]: a division's reserve population varies over a season and cannot be known
    when the template is drawn, so its slots are counted from the file. The team and seat
    collections are counted from it too, and are judged as the lineup is drawn and reviewed
    [IMG-LIN-013, IMG-LIN-014].

    Kept out of :func:`declared_capacities`, which feeds the seated-**driver** guard: a
    reserve slot count compared against every seated driver would refuse a placement for
    the wrong reason and still miss the reserve assignment that actually overflows.
    """
    catalogue = catalogue_for("lineup_template")
    try:
        capacity = catalogue.singleton_capacity(root)
    except CapacityError as exc:
        return str(exc)
    if not capacity or would_hold <= capacity:
        return None
    return (
        f"that would give the division {would_hold} reserve drivers, but the configured "
        f"lineup template declares {capacity} reserve "
        f"{'slot' if capacity == 1 else 'slots'}"
    )


def row_capacity_problem(template_key: str, root, would_hold: int) -> str | None:
    """Why *would_hold* members outgrow *template_key*'s row collection, or None.

    For the image types whose rows a **template** bounds [IMG-TPL-041]: the attendance sheet's
    drivers, and any later type of the same shape. The count cannot be frozen into the
    catalogue — a league draws as many rows as its grid needs — so it is read from the file
    being checked, at the moment a command would change the data measured against it.

    Overflow is rejected at the **earliest** moment it can be detected, with the change unapplied
    [COR-PLC-014, COR-PLC-015]. For a driver assignment that moment is the command, not the render:
    discovering it at a posting means the league has already lost the sheet.
    """
    catalogue = CATALOGUES.get(template_key)
    if catalogue is None or catalogue.rows is None or not catalogue.rows.is_derived:
        return None

    try:
        capacity = catalogue.rows.declared_capacity(root)
    except CapacityError as exc:
        # A template that cannot be counted is a fault of its own, reported where templates
        # are validated. It must not masquerade as an over-capacity here.
        del exc
        return None

    if would_hold <= capacity:
        return None
    return (
        f"the division would hold {would_hold} drivers but "
        f"{template_words(template_key)} declares {capacity} row(s)"
    )


def catalogue_for(template_key: str) -> FieldCatalogue:
    """The catalogue for *template_key*, or an empty one for a type not yet known."""
    return CATALOGUES.get(template_key, FieldCatalogue())


def declared_capacities() -> dict[str, int]:
    """Template key → **fixed** row capacity, for every type that declares one in code.

    A template-derived capacity is deliberately excluded. This feeds
    ``TemplateCapacityService.guard_image_capacity``, which counts seated **drivers**; a
    calendar's collection is **rounds**, so including it would refuse a driver placement
    because a calendar template was small, and would still miss the round-add that
    actually overflows it. Rounds are guarded on their own command instead
    (see ``round_capacity_problem`` below).

    The **lineup** is excluded twice over. Its ``rows`` capacity is *derived* from the
    template rather than fixed in code, so the filter below drops it; and its rows count
    **teams**, not drivers, so guarding a driver placement on it would refuse for the
    wrong reason. Its reserve seats are guarded at driver assignment by
    ``reserve_capacity_problem`` below — a count of reserve drivers, not of every seated
    driver.
    """
    return {
        key: catalogue.rows.capacity
        for key, catalogue in CATALOGUES.items()
        if catalogue.rows is not None
        and catalogue.rows.capacity is not None
        and catalogue.rows.capacity > 0
    }
