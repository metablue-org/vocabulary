"""Shortlist recall: do LC's own headings for real books turn up when we search?

    python -m metablue_vocab.recall DATABASE INPUT

INPUT is the file the Cataloging Assistant writes from its eval test set
(`python -m metablue_cataloging.eval.phrases export`): one JSON line per book, with LC's
subject headings for it and the phrases to search with, grouped by where they came from
(the title, the summary, a model). Search gets only the phrases, never LC's headings.

**What counts as LC's heading.** LC builds a heading from an established heading plus
subdivisions ("Rohingya (Burmese people)--Bangladesh--Pictorial works"). Search suggests
established headings, so each of LC's headings is matched to the longest established
heading it starts with: "Rohingya (Burmese people)" here, but all of
"Music--Physiological aspects", which LCSH establishes as one heading.

- Topics (650) are LCSH headings. Genres (655 with source lcgft) are LCGFT terms.
- Places (651) are LCSH headings when LCSH has them. Most countries, states and cities
  are LC name headings, which aren't in the vocabulary; FAST has them, so those are
  matched in FAST, through the form LC writes them in.
- A heading LC has since replaced counts as its replacement.
- Names (600, 610, 611, 630) aren't in the vocabulary. They are counted, not searched for.
- A heading not found at all is reported, not scored.

**What counts as found.** Each phrase is searched once. A heading is found if it comes
within the first 5 of its own shortlist (the default) for any of the book's phrases from
that source. Recall at 10 and 20 shows how much is just out of reach. "all" pools every
source's phrases.

Results are printed and saved as JSON in a "measurements" folder next to the database.
"""

import argparse
import io
import json
import sys
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from metablue_vocab.search import VocabDatabase

DEPTHS = (5, 10, 20)
POOLED = "all"
# Where each kind of LC heading is looked for, in order: (vocabulary, match LC's place forms)
_WHERE = {
    "topic": (("lcsh", False),),
    "place": (("lcsh", False), ("fast", True)),
    "genre": (("lcgft", False),),
}
_MAIN_CODES = {"a", "b"}
_SUBDIVISION_CODES = {"v", "x", "y", "z"}
_MISSES_SHOWN = 15


@dataclass(frozen=True)
class Target:
    """One of LC's headings for a book, as the heading search would suggest it."""

    book: str
    kind: str
    lc_wording: str
    uri: str
    vocabulary: str
    wording: str  # the established heading it was matched to
    how: str  # label, lc_form or replaced


@dataclass
class Tally:
    books: int = 0
    targets: int = 0
    found: dict[int, int] = field(default_factory=lambda: dict.fromkeys(DEPTHS, 0))

    def share(self, depth: int) -> float:
        return self.found[depth] / self.targets if self.targets else 0.0


@dataclass
class Miss:
    book: str
    kind: str
    lc_wording: str
    wording: str
    uri: str
    best_rank: int | None  # its best place beyond the deepest depth, if seen at all


@dataclass
class Recall:
    snapshot_date: str
    books: int
    lc_headings: dict[str, int]  # by kind, before matching
    unmatched: list[dict[str, str]]  # LC headings with no established heading in reach
    matched_by: dict[str, int]  # how targets were matched: label, lc_form, replaced
    shortened: int  # targets matched to a shorter heading than LC's full wording
    by_source: dict[str, dict[str, Tally]]  # source -> kind (and "every kind") -> tally
    phrases: dict[str, int]  # source -> phrases searched
    misses: list[Miss]  # pooled, at the deepest depth


def wordings(subfields: list[list[str]]) -> list[str]:
    """A heading's wording and each shorter one, longest first: all subdivisions, then one
    fewer, down to the main heading alone."""
    main = " ".join(value for code, value in subfields if code in _MAIN_CODES)
    subdivisions = [value for code, value in subfields if code in _SUBDIVISION_CODES]
    if not main:
        return []
    return ["--".join([main, *subdivisions[:n]]) for n in range(len(subdivisions), -1, -1)]


def match(vocab: VocabDatabase, book: str, subject: dict[str, Any]) -> Target | None:
    """The established heading one of LC's headings starts with, or None."""
    kind = subject["kind"]
    candidates = wordings(subject["subfields"])
    if kind not in _WHERE or not candidates:
        return None
    for vocabulary, lc_forms in _WHERE[kind]:
        for wording in candidates:
            found = vocab.with_wording(wording, vocabulary, lc_forms)
            if found:
                uri, how = found[0]
                return Target(book, kind, candidates[0], uri, vocabulary, wording, how)
    return None


def best_ranks(
    vocab: VocabDatabase, phrases: Iterable[str], seen: dict[str, dict[str, int]]
) -> dict[str, int]:
    """Each heading's best place in its own shortlist across these phrases. Searches are
    remembered in seen, so a phrase that comes up again isn't searched twice."""
    best: dict[str, int] = {}
    for phrase in phrases:
        if phrase not in seen:
            seen[phrase] = {}
            for candidate in vocab.search(phrase, per_category=max(DEPTHS)):
                seen[phrase].setdefault(candidate.uri, candidate.rank)
        for uri, rank in seen[phrase].items():
            if rank < best.get(uri, rank + 1):
                best[uri] = rank
    return best


def measure(vocab: VocabDatabase, books: list[dict[str, Any]]) -> Recall:
    lc_headings: dict[str, int] = {}
    unmatched: list[dict[str, str]] = []
    matched_by: dict[str, int] = {}
    shortened = 0
    sources = sorted({source for book in books for source in book["phrases"]}) + [POOLED]
    by_source: dict[str, dict[str, Tally]] = {s: {} for s in sources}
    phrase_counts = dict.fromkeys(sources, 0)
    seen: dict[str, dict[str, int]] = {}
    misses: list[Miss] = []
    deepest = max(DEPTHS)

    for book in books:
        targets: dict[str, Target] = {}
        for subject in book["subjects"]:
            lc_headings[subject["kind"]] = lc_headings.get(subject["kind"], 0) + 1
            if subject["kind"] == "name":
                continue
            target = match(vocab, book["id"], subject)
            if target is None:
                wording = "--".join(value for _, value in subject["subfields"])
                unmatched.append({"book": book["id"], "kind": subject["kind"], "lc": wording})
                continue
            if target.uri not in targets:
                targets[target.uri] = target
                matched_by[target.how] = matched_by.get(target.how, 0) + 1
                shortened += target.wording != target.lc_wording

        pooled: list[str] = []
        for source in sources:
            phrases = book["phrases"].get(source, []) if source != POOLED else pooled
            if source != POOLED:
                pooled += phrases
            if not phrases:
                continue
            phrase_counts[source] += len(phrases)
            ranks = best_ranks(vocab, phrases, seen)
            for kind in ("every kind", *sorted({t.kind for t in targets.values()})):
                tally = by_source[source].setdefault(kind, Tally())
                tally.books += 1
                for target in targets.values():
                    if kind not in (target.kind, "every kind"):
                        continue
                    tally.targets += 1
                    for depth in DEPTHS:
                        tally.found[depth] += ranks.get(target.uri, deepest + 1) <= depth
            if source == POOLED:
                for target in targets.values():
                    rank = ranks.get(target.uri)
                    if rank is None or rank > deepest:
                        misses.append(
                            Miss(
                                book["id"],
                                target.kind,
                                target.lc_wording,
                                target.wording,
                                target.uri,
                                rank,
                            )
                        )

    return Recall(
        vocab.snapshot_date,
        len(books),
        lc_headings,
        unmatched,
        matched_by,
        shortened,
        by_source,
        phrase_counts,
        misses,
    )


def report(result: Recall) -> str:
    """The results in plain words."""
    kinds = ("every kind", "topic", "place", "genre")
    scored = sum(result.matched_by.values())
    lines = [
        f"Snapshot {result.snapshot_date}: shortlist recall on {result.books} books",
        "",
        "LC's headings: "
        + ", ".join(f"{n} {kind}" for kind, n in sorted(result.lc_headings.items())),
        f"  Scored: {scored} distinct headings matched to the vocabulary "
        + "("
        + ", ".join(f"{n} by {how}" for how, n in sorted(result.matched_by.items()))
        + f"; {result.shortened} by a shorter heading than LC's full wording)",
        f"  Not scored: {result.lc_headings.get('name', 0)} names (not in the vocabulary), "
        f"{len(result.unmatched)} headings with no match",
        "",
        "Share of LC's headings in the top 5 / 10 / 20 of their shortlist",
    ]
    for source, tallies in result.by_source.items():
        overall = tallies.get("every kind")
        if overall is None:
            continue
        lines.append(
            f"  {source} ({overall.books} books, {result.phrases[source]} phrases searched)"
        )
        for kind in kinds:
            tally = tallies.get(kind)
            if tally is None or not tally.targets:
                continue
            shares = " / ".join(f"{tally.share(d):.0%}" for d in DEPTHS)
            lines.append(f"    {kind:10} {shares}   of {tally.targets}")
    lines += ["", f"Not found in the top {max(DEPTHS)} with every phrase pooled (first few):"]
    for miss in result.misses[:_MISSES_SHOWN]:
        lines.append(f"  {miss.book} {miss.kind}: {miss.wording} (LC: {miss.lc_wording})")
    if result.unmatched:
        lines += ["", "LC headings with no match in the vocabulary (first few):"]
        for item in result.unmatched[:_MISSES_SHOWN]:
            lines.append(f"  {item['book']} {item['kind']}: {item['lc']}")
    return "\n".join(lines)


def read_books(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Measure shortlist recall on LC's headings for real books."
    )
    parser.add_argument("database", type=Path)
    parser.add_argument("input", type=Path, help="the Cataloging Assistant's recall input")
    parser.add_argument(
        "--out", type=Path, help="where to save the JSON (default: measurements/ by the database)"
    )
    args = parser.parse_args(argv)
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles default to an older encoding

    measured = datetime.now().astimezone()
    vocab = VocabDatabase(args.database)
    try:
        result = measure(vocab, read_books(args.input))
    finally:
        vocab.close()
    print(report(result))

    out = args.out or (
        args.database.parent / "measurements" / f"recall-{measured:%Y-%m-%d-%H%M%S}.json"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    saved = {
        "measured": measured.isoformat(timespec="seconds"),
        "database": args.database.name,
        "input": args.input.name,
        "depths": list(DEPTHS),
        **asdict(result),
    }
    out.write_text(json.dumps(saved, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"\nSaved {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
