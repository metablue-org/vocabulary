"""The Library of Congress Classification outline, and matching class numbers to it.

The outline file has one range per line, "<range><tab><caption>", such as
"ML3469-3541<tab>Popular music". Three shapes of range occur: a whole letter class
("PR"), numbers within a class ("QD1-999" or "ML47"), and a span of classes
("KJA-KKZ", common in law).
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass

from metablue_vocab.model import ClassNumber

_RANGE = re.compile(
    r"^(?P<letters>[A-Z]{1,3})"
    r"(?:(?P<start>\d+(?:\.\d+)?)(?:-(?P<end>\d+(?:\.\d+)?))?|-(?P<letters_end>[A-Z]{1,3}))?$"
)
_CLASS_NUMBER = re.compile(r"^\s*(?P<letters>[A-Z]{1,3})\s*(?P<number>\d+(?:\.\d+)?)?")
# A class number starts with one to three capital letters, then a number or nothing.
_CLASS_LETTERS = re.compile(r"^([A-Z]{1,3})\s*(?=\d|$)")
_TRAILING_CAPTION = re.compile(r"^(?P<number>.*?)\s*\((?P<caption>[^()]*)\)$")


def class_number(
    start: str, end: str | None = None, caption: str | None = None
) -> ClassNumber | None:
    """A tidied class number or span, or None if `start` isn't a class number.

    Sources hold some things that aren't LC class numbers (place codes such as
    "n-us-mi"), and some span ends that aren't numbers:
    - An end with only digits ("PS861" to "862") borrows the class letters.
    - An end starting with a point ("PL5489.3" to ".395") borrows everything
      before the start's first point.
    - An end in another class is usually a split Cutter number, so it is dropped.
    - An end that is a word ("Biography") is a misplaced caption.
    """
    start = start.strip()
    letters = _CLASS_LETTERS.match(start)
    if not letters:
        return None
    if end is not None:
        end = end.strip()
        end_letters = _CLASS_LETTERS.match(end)
        if end[:1].isdigit():
            end = letters[1] + end
        elif end[:1] == "." and "." in start:
            end = start.split(".", 1)[0] + end
        elif not end_letters or end_letters[1] != letters[1]:
            if (
                caption is None
                and any(c.islower() for c in end)
                and not any(c.isdigit() for c in end)
            ):
                caption = end
            end = None
    return ClassNumber(start, end or None, caption)


def parse_class_text(text: str) -> ClassNumber | None:
    """A class number written as one string, as LC's linked data gives them.

    For example "QB454-QB454.2", "M358-359", "PL5489.3-.395" or "QL737.U53(Zoology)".
    """
    caption = None
    if match := _TRAILING_CAPTION.match(text.strip()):
        text, caption = match["number"], match["caption"].strip() or None
    start, _, end = text.partition("-")
    return class_number(start, end or None, caption)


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
