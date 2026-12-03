"""Stream MARC 21 authority records out of MARCXML, one at a time.

The vocabulary files hold millions of records, so nothing here loads a whole file.
The files are downloaded data and are treated as untrusted: they are only read,
never extracted to disk.
"""

import xml.etree.ElementTree as ET
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import IO

_NS = "{http://www.loc.gov/MARC21/slim}"


@dataclass(frozen=True)
class DataField:
    tag: str
    ind1: str
    ind2: str
    subfields: tuple[tuple[str, str], ...]

    def first(self, code: str) -> str | None:
        return next((value for c, value in self.subfields if c == code), None)

    def all(self, code: str) -> list[str]:
        return [value for c, value in self.subfields if c == code]


@dataclass
class Record:
    leader: str = ""
    control: dict[str, str] = field(default_factory=dict)
    fields: list[DataField] = field(default_factory=list)


def _to_record(element: ET.Element) -> Record:
    record = Record()
    for child in element:
        name = child.tag.removeprefix(_NS)
        if name == "leader":
            record.leader = child.text or ""
        elif name == "controlfield":
            record.control[child.get("tag", "")] = (child.text or "").strip()
        elif name == "datafield":
            subfields = tuple(
                (sub.get("code", ""), text) for sub in child if (text := (sub.text or "").strip())
            )
            record.fields.append(
                DataField(
                    child.get("tag", ""),
                    child.get("ind1", " "),
                    child.get("ind2", " "),
                    subfields,
                )
            )
    return record


def iter_records(stream: IO[bytes]) -> Iterator[Record]:
    """Yield each record in a MARCXML stream, freeing memory as it goes."""
    # Python's XML parser (expat 2.4.1+) blocks "billion laughs" expansion, and
    # ElementTree never fetches external entities, so the standard library is enough here.
    events = ET.iterparse(stream, events=("start", "end"))  # noqa: S314
    root: ET.Element | None = None
    for event, element in events:
        if root is None:
            root = element
        if event == "end" and element.tag.removeprefix(_NS) == "record":
            yield _to_record(element)
            element.clear()
            if element is not root:
                root.clear()
