"""Read FAST headings from OCLC's MARCXML authority files.

FAST (Faceted Application of Subject Terminology) is made available by OCLC under
the ODC Attribution License. FAST_NOTICE has to be shown wherever its data is.
"""

import re
from urllib.parse import urlsplit

from metablue_vocab.marc import DataField, Record
from metablue_vocab.model import (
    ClassNumber,
    ExternalLink,
    Heading,
    LcLink,
    Relation,
)

FAST_NOTICE = (
    "This database contains information from FAST (Faceted Application of Subject "
    "Terminology) Data which is made available by OCLC Online Computer Library Center, "
    "Inc. under the ODC Attribution License."
)

# OCLC's file name -> (category, the MARC tag its headings use).
FACET_FILES: dict[str, tuple[str, str]] = {
    "FASTPersonal.marcxml": ("personal", "100"),
    "FASTCorporate.marcxml": ("corporate", "110"),
    "FASTMeeting.marcxml": ("meeting", "111"),
    "FASTTitle.marcxml": ("title", "130"),
    "FASTEvent.marcxml": ("event", "147"),
    "FASTChronological.marcxml": ("chronological", "148"),
    "FASTTopical.marcxml": ("topical", "150"),
    "FASTGeographic.marcxml": ("geographic", "151"),
    "FASTFormGenre.marcxml": ("genre_form", "155"),
}

_SUBDIVISIONS = frozenset("vxyz")
# $i describes a relationship and $w is a control code, so neither is part of a
# heading. Number codes ($0, $1, $2...) hold identifiers.
_NOT_LABEL = frozenset("iw")

_FAST_PREFIX = "(OCoLC)fst"
_LC_PREFIX = "(DLC)"
_LC_KINDS: tuple[tuple[str, str, str], ...] = (
    # (identifier prefix, vocabulary, id.loc.gov path)
    ("sh", "lcsh", "subjects"),
    ("sj", "lcshac", "childrensSubjects"),
    ("gf", "lcgft", "genreForms"),
    ("dg", "lcdgt", "demographicTerms"),
    ("n", "lcnaf", "names"),
)
_OUTSIDE_SOURCES = {
    "wikipedia.org": "wikipedia",
    "wikidata.org": "wikidata",
    "geonames.org": "geonames",
    "viaf.org": "viaf",
}
_USAGE = re.compile(r"^(LC|WC) \(\d{4}\) Subject Usage: ([\d,]+)$")
# An LC class number starts with one to three capital letters, then a number or nothing.
_CLASS_LETTERS = re.compile(r"^([A-Z]{1,3})\s*(?=\d|$)")
_NOTE_TAGS = frozenset({"360", "678", "680", "681"})
# Leader position 5: d = deleted, x = deleted and replaced, s = deleted and split.
_DELETED_STATUSES = frozenset("dxs")


def source_url(file_name: str) -> str:
    return f"https://researchworks.oclc.org/researchdata/fast/{file_name}.zip"


def assemble_label(datafield: DataField) -> str:
    """Join subfields the way a catalog shows them, with "--" before subdivisions."""
    label = ""
    for code, value in datafield.subfields:
        if not code.isalpha() or code in _NOT_LABEL:
            continue
        if not label:
            label = value
        else:
            label += ("--" if code in _SUBDIVISIONS else " ") + value
    return label


def fast_uri(number: str) -> str:
    return f"http://id.worldcat.org/fast/{int(number)}"


def _fast_targets(datafield: DataField) -> list[str]:
    targets = []
    for value in datafield.all("0"):
        number = value.removeprefix(_FAST_PREFIX).strip()
        if value.startswith(_FAST_PREFIX) and number.isdigit():
            targets.append(fast_uri(number))
    return targets


def _lc_link(datafield: DataField) -> LcLink | None:
    for value in datafield.all("0"):
        if not value.startswith(_LC_PREFIX):
            continue
        lc_id = "".join(value.removeprefix(_LC_PREFIX).split())
        for prefix, vocabulary, path in _LC_KINDS:
            if lc_id.startswith(prefix):
                uri = f"http://id.loc.gov/authorities/{path}/{lc_id}"
                return LcLink(vocabulary, lc_id, uri, assemble_label(datafield), datafield.tag)
    return None


def _outside_source(url: str, stated: str | None) -> str:
    if stated:
        return stated
    host = urlsplit(url).hostname or ""
    for domain, name in _OUTSIDE_SOURCES.items():
        if host == domain or host.endswith("." + domain):
            return name
    return host


def _external_links(datafield: DataField) -> list[ExternalLink]:
    return [
        ExternalLink(
            _outside_source(url, datafield.first("2")),
            url,
            assemble_label(datafield),
            datafield.first("4"),
        )
        for code, url in datafield.subfields
        if code in {"0", "1"} and url.startswith(("http://", "https://"))
    ]


def class_number(datafield: DataField) -> ClassNumber | None:
    """An 053 class number, or None if it isn't one.

    FAST's 053 fields hold some things that aren't LC class numbers (place codes such
    as "n-us-mi"), and some span ends that aren't numbers. An end with only digits
    ("PS861" to "862") borrows the class letters. An end in another class is
    usually a split Cutter number, so it is dropped. An end that is a word
    ("Biography") is a misplaced caption.
    """
    start = (datafield.first("a") or "").strip()
    letters = _CLASS_LETTERS.match(start)
    if not letters:
        return None
    end = datafield.first("b")
    caption = datafield.first("c")
    if end is not None:
        end_letters = _CLASS_LETTERS.match(end)
        if end[:1].isdigit():
            end = letters[1] + end
        elif not end_letters or end_letters[1] != letters[1]:
            if (
                caption is None
                and any(c.islower() for c in end)
                and not any(c.isdigit() for c in end)
            ):
                caption = end
            end = None
    return ClassNumber(start, end, caption)


def _relation_kind(datafield: DataField) -> str:
    code = (datafield.first("w") or "")[:1]
    return {"g": "broader", "h": "narrower", "a": "earlier", "b": "later"}.get(code, "related")


def _add_field(heading: Heading, datafield: DataField) -> None:
    tag = datafield.tag
    if "400" <= tag < "480":
        if text := assemble_label(datafield):
            heading.variants.append(text)
    elif "500" <= tag < "580":
        targets = _fast_targets(datafield)
        heading.relations.append(
            Relation(
                _relation_kind(datafield),
                targets[0] if targets else None,
                assemble_label(datafield),
            )
        )
    elif tag == "682":
        # What replaced a deleted heading, as one or more FAST identifiers.
        heading.relations.extend(
            Relation("replaced_by", target, "") for target in _fast_targets(datafield)
        )
    elif "700" <= tag < "780":
        # 78X fields link subdivisions, not this heading, so they are left out.
        if link := _lc_link(datafield):
            heading.lc_links.append(link)
        heading.external_links.extend(_external_links(datafield))
    elif tag == "053":
        if number := class_number(datafield):
            heading.class_numbers.append(number)
    elif tag in _NOTE_TAGS:
        if text := " ".join(v for c, v in datafield.subfields if c.isalpha() and c != "w"):
            heading.notes.append((tag, text))
    elif tag == "688":
        if match := _USAGE.match(datafield.first("a") or ""):
            count = int(match.group(2).replace(",", ""))
            if match.group(1) == "LC":
                heading.usage_lc = count
            else:
                heading.usage_wc = count
    elif tag == "034":
        if parts := [v for c, v in datafield.subfields if c in {"d", "e", "f", "g"}]:
            heading.coordinates = " ".join(parts)


def parse_heading(record: Record, category: str, expected_tag: str) -> Heading | None:
    """Turn one FAST record into a Heading. Returns None if it has no heading.

    A heading under an unexpected MARC tag raises, because it means the source
    file isn't what its name says.
    """
    main = next((f for f in record.fields if f.tag.startswith("1")), None)
    control_number = record.control.get("001", "")
    number = control_number.removeprefix("fst")
    if main is None or not number.isdigit():
        return None
    if main.tag != expected_tag:
        raise ValueError(f"{control_number}: heading tag {main.tag}, expected {expected_tag}")
    label = assemble_label(main)
    if not label:
        return None

    heading = Heading(
        uri=fast_uri(number),
        local_id=control_number,
        vocabulary="fast",
        category=category,
        marc_tag=main.tag,
        label=label,
        status="deleted" if record.leader[5:6] in _DELETED_STATUSES else "current",
    )
    for datafield in record.fields:
        _add_field(heading, datafield)

    heading.external_links = list({link.url: link for link in heading.external_links}.values())
    heading.variants = list(dict.fromkeys(heading.variants))
    return heading
