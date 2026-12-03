"""The Library of Congress Classification outline, and matching class numbers to it.

The outline file has one range per line, "<range><tab><caption>", such as
"ML3469-3541<tab>Popular music". Three shapes of range occur: a whole letter class
("PR"), numbers within a class ("QD1-999" or "ML47"), and a span of classes
("KJA-KKZ", common in law).
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass

_RANGE = re.compile(
    r"^(?P<letters>[A-Z]{1,3})"
    r"(?:(?P<start>\d+(?:\.\d+)?)(?:-(?P<end>\d+(?:\.\d+)?))?|-(?P<letters_end>[A-Z]{1,3}))?$"
)
_CLASS_NUMBER = re.compile(r"^\s*(?P<letters>[A-Z]{1,3})\s*(?P<number>\d+(?:\.\d+)?)?")


@dataclass(frozen=True)
class OutlineRange:
    code: str
    caption: str
    letters: str
    letters_end: str | None
    start: float | None
    end: float | None

    def covers(self, letters: str, low: float | None, high: float | None) -> bool:
        """Whether numbers low to high in the class `letters` all fall inside this range."""
        if self.letters_end is not None:
            return self.letters <= letters <= self.letters_end
        if letters != self.letters:
            return False
        if self.start is None or self.end is None:
            return True
        if low is None or high is None:
            return False
        return self.start <= low and high <= self.end

    @property
    def width(self) -> tuple[int, float]:
        """Sorts narrow ranges before wide ones."""
        if self.letters_end is not None:
            return (2, 0.0)
        if self.start is None or self.end is None:
            return (1, 0.0)
        return (0, self.end - self.start)


def parse_range(code: str, caption: str) -> OutlineRange:
    match = _RANGE.match("".join(code.split()).upper())
    if not match:
        raise ValueError(f"not an LCC range: {code!r}")
    start = float(match["start"]) if match["start"] else None
    end = float(match["end"]) if match["end"] else start
    return OutlineRange(match[0], caption, match["letters"], match["letters_end"], start, end)


def parse_outline(lines: Iterable[str]) -> list[OutlineRange]:
    ranges: dict[str, OutlineRange] = {}
    for line_number, raw in enumerate(lines, start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = re.split(r"\t|\s{2,}", line, maxsplit=1)
        if len(parts) != 2 or not parts[1].strip():
            raise ValueError(f"line {line_number}: expected '<range><tab><caption>', got {raw!r}")
        parsed = parse_range(parts[0], parts[1].strip())
        if parsed.code in ranges:
            raise ValueError(f"line {line_number}: range {parsed.code} appears twice")
        ranges[parsed.code] = parsed
    if not ranges:
        raise ValueError("the outline has no ranges")
    return list(ranges.values())


class Outline:
    def __init__(self, ranges: list[OutlineRange]) -> None:
        self.ranges = ranges
        self._by_letters: dict[str, list[OutlineRange]] = {}
        self._spans = [r for r in ranges if r.letters_end is not None]
        for item in ranges:
            if item.letters_end is None:
                self._by_letters.setdefault(item.letters, []).append(item)

    def _candidates(self, letters: str) -> list[OutlineRange]:
        return self._by_letters.get(letters, []) + self._spans

    def parent(self, child: OutlineRange) -> OutlineRange | None:
        """The narrowest wider range that contains this one."""
        if child.letters_end is not None:
            return None
        wider = [
            r
            for r in self._candidates(child.letters)
            if r.width > child.width and r.covers(child.letters, child.start, child.end)
        ]
        return min(wider, key=lambda r: r.width, default=None)

    def path(self, item: OutlineRange) -> list[str]:
        """Captions from the broadest range down to this one."""
        captions = [item.caption]
        current = self.parent(item)
        while current is not None:
            captions.append(current.caption)
            current = self.parent(current)
        return captions[::-1]

    def locate(self, start: str, end: str | None = None) -> OutlineRange | None:
        """The narrowest range holding a class number, or a start-to-end pair of them."""
        first = _CLASS_NUMBER.match(start.upper())
        if not first:
            return None
        letters = first["letters"]
        low = float(first["number"]) if first["number"] else None
        high = low
        last = _CLASS_NUMBER.match(end.upper()) if end else None
        if last and last["letters"] == letters and last["number"] and low is not None:
            high = max(low, float(last["number"]))
        matches = [r for r in self._candidates(letters) if r.covers(letters, low, high)]
        return min(matches, key=lambda r: r.width, default=None)
