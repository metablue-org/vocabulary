"""One vocabulary heading, in the shape the database stores it."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Relation:
    kind: str  # broader, narrower, related, earlier, later, replaced_by or component
    target_uri: str | None
    target_label: str
    position: int | None = None  # a component's place in a pre-combined heading, from 1


@dataclass(frozen=True)
class LcLink:
    """A link from a heading to a Library of Congress authority record."""

    vocabulary: str  # lcsh, lcshac, lcgft, lcdgt or lcnaf
    lc_id: str
    uri: str
    label: str
    marc_tag: str


@dataclass(frozen=True)
class ExternalLink:
    """A link outside the Library of Congress. Kept as a link only; no text is copied."""

    source: str
    url: str
    label: str
    relation: str | None = None


@dataclass(frozen=True)
class ClassNumber:
    start: str
    end: str | None = None
    caption: str | None = None


@dataclass
class Heading:
    uri: str
    local_id: str
    vocabulary: str
    category: str
    marc_tag: str
    label: str
    status: str = "current"  # current, deleted or conflict
    # simple; precombined (LC headings that include subdivisions, such as
    # "Land use--Planning"); or subdivision (LC's subdivision records, never
    # suggested on their own). See ADR 0004.
    form: str = "simple"
    usage_lc: int | None = None
    usage_wc: int | None = None
    coordinates: str | None = None
    variants: list[str] = field(default_factory=list)  # "used for" forms
    earlier_forms: list[str] = field(default_factory=list)  # wordings LC used before
    relations: list[Relation] = field(default_factory=list)
    lc_links: list[LcLink] = field(default_factory=list)
    external_links: list[ExternalLink] = field(default_factory=list)
    notes: list[tuple[str, str]] = field(default_factory=list)  # (MARC tag, text)
    class_numbers: list[ClassNumber] = field(default_factory=list)
    codes: list[tuple[str, str]] = field(default_factory=list)  # (scheme, code)
