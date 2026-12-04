"""Read LCSH and LCGFT from id.loc.gov's MADS/RDF bulk files (ADR 0004).

Each line of LC's JSON-LD file is one small JSON document: one record, plus the
pieces it points to (alternate forms, class numbers, the parts of a pre-combined
heading). The record is the item that carries LC's admin metadata; it is usually
first on the line, but not always.

LC's subject data is in the public domain in the United States.
"""

import gzip
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, Any

from metablue_vocab.lcc import parse_class_text
from metablue_vocab.model import ClassNumber, Heading, Relation

LC_NOTICE = (
    "Library of Congress Subject Headings and Genre/Form Terms, from id.loc.gov. "
    "Public domain in the United States."
)
# LC's file name (without .gz) -> the vocabulary it holds.
FILES: dict[str, str] = {
    "subjects.madsrdf.jsonld": "lcsh",
    "genreForms.madsrdf.jsonld": "lcgft",
}

_CATEGORY_BY_TAG = {
    "100": "personal",
    "110": "corporate",
    "111": "meeting",
    "130": "title",
    "150": "topical",
    "151": "geographic",
    "155": "genre_form",
    "180": "topical",
    "181": "geographic",
    "182": "chronological",
    "185": "genre_form",
}
_SUBDIVISION_TAGS = frozenset({"180", "181", "182", "185"})
# Deleted records give no MARC tag, so their category comes from their MADS type.
_CATEGORY_BY_TYPE = {
    "madsrdf:Topic": "topical",
    "madsrdf:ComplexSubject": "topical",
    "madsrdf:Geographic": "geographic",
    "madsrdf:HierarchicalGeographic": "geographic",
    "madsrdf:GenreForm": "genre_form",
    "madsrdf:CorporateName": "corporate",
    "madsrdf:FamilyName": "personal",
    "madsrdf:PersonalName": "personal",
    "madsrdf:ConferenceName": "meeting",
    "madsrdf:Title": "title",
    "madsrdf:NameTitle": "title",
    "madsrdf:Temporal": "chronological",
}
# LC's notes, under the MARC tags they come from.
_NOTE_TAGS = {
    "madsrdf:note": "680",
    "madsrdf:exampleNote": "681",
    "madsrdf:deletionNote": "682",
    "madsrdf:historyNote": "688",
    "madsrdf:editorialNote": "667",
}
# LC adds this editorial note to every record it generates; it says nothing about the heading.
_GENERATED_NOTE = "[Resource automatically generated"
_GENERATED_SUFFIX = "-781"
_PATTERN_PREFIX = "collection_PatternHeading"
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}")


@dataclass(frozen=True)
class GeneratedForm:
    """LC's form of a place for use after a topic, such as "Oregon--Trail Creek Watershed
    (Jackson County)". It is stored as another form of the place, not as a heading."""

    place_uri: str
    uri: str
    label: str


@dataclass
class Parsed:
    """What one line of LC's file holds."""

    kind: str  # heading, precombined, subdivision, deleted, generated_form or skipped
    heading: Heading | None = None
    generated_form: GeneratedForm | None = None
    # LC's own list of narrower terms. The database works narrower terms out from
    # broader links instead; this list is only used to check that.
    narrower: list[str] = field(default_factory=list)
    changed: str | None = None  # the newest change date in the record's admin metadata


def iter_lines(path: Path) -> Iterator[str]:
    """The lines of an LC file, compressed (.gz, as LC gives them) or not."""
    stream: IO[str]
    if path.suffix == ".gz":
        stream = gzip.open(path, "rt", encoding="utf-8")
    else:
        stream = path.open(encoding="utf-8")
    with stream:
        for line in stream:
            if line.strip():
                yield line


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _texts(value: Any) -> list[str]:
    """Plain strings from a JSON-LD value: a string, {"@value": ...}, or a list of those."""
    texts = []
    for item in _as_list(value):
        text = item.get("@value") if isinstance(item, dict) else item
        if isinstance(text, str) and text.strip():
            texts.append(text.strip())
    return texts


def _first_text(value: Any) -> str:
    texts = _texts(value)
    return texts[0] if texts else ""


def _refs(record: dict[str, Any], key: str) -> list[str]:
    return [
        item["@id"]
        for item in _as_list(record.get(key))
        if isinstance(item, dict) and isinstance(item.get("@id"), str)
    ]


def _is_blank(identifier: str) -> bool:
    return identifier.startswith("_:")


def _node_label(node: dict[str, Any] | None) -> str:
    if node is None:
        return ""
    return _first_text(node.get("madsrdf:authoritativeLabel")) or _first_text(
        node.get("madsrdf:variantLabel")
    )


def _newest_change(record: dict[str, Any], nodes: dict[str, dict[str, Any]]) -> str | None:
    dates = []
    for ref in _refs(record, "madsrdf:adminMetadata"):
        for text in _texts(nodes.get(ref, {}).get("ri:recordChangeDate")):
            if match := _DATE.match(text):
                dates.append(match[0])
    return max(dates, default=None)


def _links(
    record: dict[str, Any], nodes: dict[str, dict[str, Any]], key: str, kind: str
) -> list[Relation]:
    """Links to other headings. One written out on the line keeps its wording only."""
    links = []
    for ref in _refs(record, key):
        if _is_blank(ref):
            if label := _node_label(nodes.get(ref)):
                links.append(Relation(kind, None, label))
        else:
            links.append(Relation(kind, ref, _node_label(nodes.get(ref))))
    return links


def _components(
    record: dict[str, Any], nodes: dict[str, dict[str, Any]], label: str
) -> list[Relation]:
    """The parts of a pre-combined heading, in order.

    A part that is a record of its own gives only its identifier, so its wording is
    taken from the heading itself when the heading splits into the same number of parts.
    """
    listed = record.get("madsrdf:componentList")
    refs = [
        item["@id"]
        for item in (listed.get("@list", []) if isinstance(listed, dict) else [])
        if isinstance(item, dict) and isinstance(item.get("@id"), str)
    ]
    words = label.split("--")
    parts = []
    for position, ref in enumerate(refs, start=1):
        wording = _node_label(nodes.get(ref)) or (
            words[position - 1] if len(words) == len(refs) else ""
        )
        target = None if _is_blank(ref) else ref
        parts.append(Relation("component", target, wording, position))
    return parts


def _class_numbers(record: dict[str, Any], nodes: dict[str, dict[str, Any]]) -> list[ClassNumber]:
    """Class numbers given as an identifier (".../classification/N6494.M78") or as text
    ("M20-M39"), tidied by the same rules as FAST's."""
    numbers: dict[tuple[str, str | None], ClassNumber] = {}
    for ref in _refs(record, "madsrdf:classification"):
        texts = (
            _texts(nodes.get(ref, {}).get("madsrdf:code"))
            if _is_blank(ref)
            else [ref.rsplit("/", 1)[-1]]
        )
        for text in texts:
            if number := parse_class_text(text):
                numbers.setdefault((number.start, number.end), number)
    return list(numbers.values())


def _codes(record: dict[str, Any]) -> list[tuple[str, str]]:
    codes = []
    for item in _as_list(record.get("madsrdf:code")):
        if isinstance(item, dict) and isinstance(item.get("@value"), str):
            scheme = str(item.get("@type", "")).rsplit("/", 1)[-1] or "code"
            codes.append((scheme, item["@value"].strip()))
    for ref in _refs(record, "madsrdf:usePatternCollection"):
        codes.append(("lc_pattern", ref.rsplit("/", 1)[-1].removeprefix(_PATTERN_PREFIX)))
    return list(dict.fromkeys(codes))


def _notes(record: dict[str, Any]) -> list[tuple[str, str]]:
    notes = []
    for key, tag in _NOTE_TAGS.items():
        for text in _texts(record.get(key)):
            if not text.startswith(_GENERATED_NOTE):
                notes.append((tag, text))
    return notes


def _alternate_labels(
    record: dict[str, Any], nodes: dict[str, dict[str, Any]], key: str
) -> list[str]:
    labels = [_node_label(nodes.get(ref)) for ref in _refs(record, key)]
    return list(dict.fromkeys(label for label in labels if label))


def parse_line(line: str, vocabulary: str) -> Parsed:
    """Turn one line of LC's MADS/RDF JSON-LD file into what the database stores.

    A line without exactly one record raises, because it means LC's file format has
    changed and the build should stop rather than store a partial vocabulary.
    """
    graph = json.loads(line).get("@graph")
    if not isinstance(graph, list):
        raise ValueError("expected a JSON-LD @graph on each line")
    nodes = {n["@id"]: n for n in graph if isinstance(n, dict) and "@id" in n}
    records = [n for n in nodes.values() if "madsrdf:adminMetadata" in n]
    if len(records) != 1:
        raise ValueError(f"expected one record on the line, found {len(records)}")
    record = records[0]
    uri: str = record["@id"]
    types = set(_as_list(record.get("@type")))
    deleted = "madsrdf:DeprecatedAuthority" in types
    changed = _newest_change(record, nodes)

    if uri.endswith(_GENERATED_SUFFIX):
        label = _first_text(record.get("madsrdf:authoritativeLabel"))
        if deleted or not label:
            return Parsed("skipped", changed=changed)
        place = uri.removesuffix(_GENERATED_SUFFIX)
        return Parsed(
            "generated_form", generated_form=GeneratedForm(place, uri, label), changed=changed
        )

    label = _first_text(
        record.get("madsrdf:variantLabel" if deleted else "madsrdf:authoritativeLabel")
    )
    if not label:
        return Parsed("skipped", changed=changed)
    tag = _first_text(record.get("bflc:marcKey"))[:3]
    if "madsrdf:NameTitle" in types:
        category = "title"
    else:
        category = _CATEGORY_BY_TAG.get(tag) or next(
            (_CATEGORY_BY_TYPE[t] for t in sorted(types) if t in _CATEGORY_BY_TYPE), "topical"
        )
    if tag in _SUBDIVISION_TAGS:
        form = "subdivision"
    elif "madsrdf:ComplexSubject" in types:
        form = "precombined"
    else:
        form = "simple"

    heading = Heading(
        uri=uri,
        local_id=uri.rsplit("/", 1)[-1],
        vocabulary=vocabulary,
        category=category,
        marc_tag=tag,
        label=label,
        status="deleted" if deleted else "current",
        form=form,
    )
    # LC lists an earlier wording among the alternate forms too, flagged as earlier.
    heading.earlier_forms = _alternate_labels(record, nodes, "madsrdf:hasEarlierEstablishedForm")
    heading.variants = [
        text
        for text in _alternate_labels(record, nodes, "madsrdf:hasVariant")
        if text not in heading.earlier_forms
    ]
    heading.relations = [
        *_links(record, nodes, "madsrdf:hasBroaderAuthority", "broader"),
        *_links(record, nodes, "madsrdf:hasReciprocalAuthority", "related"),
        *_links(record, nodes, "madsrdf:useInstead", "replaced_by"),
        *_components(record, nodes, label),
    ]
    heading.notes = _notes(record)
    heading.class_numbers = _class_numbers(record, nodes)
    heading.codes = _codes(record)

    kind = "deleted" if deleted else ("heading" if form == "simple" else form)
    narrower = [ref for ref in _refs(record, "madsrdf:hasNarrowerAuthority") if not _is_blank(ref)]
    return Parsed(kind, heading=heading, narrower=narrower, changed=changed)


def download_url(file_name: str) -> str:
    name = file_name.removesuffix(".gz")
    return f"https://id.loc.gov/download/authorities/{name}.gz"
