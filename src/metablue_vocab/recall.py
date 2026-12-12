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
source's phrases; `--sources` chooses which sources are read, and so which are pooled.

**Near misses (partial credit).** The strict score counts only LC's own heading. A second
score also counts a heading as found when search found one directly broader or narrower
than it, by the links its own vocabulary records: the broader terms in its LCSH, LCGFT or
FAST entry, and the headings whose entries list it as broader. Nothing is judged by a
model. When neither turns up but LC's heading is pre-combined ("Music--Physiological
aspects") and search found its main heading ("Music"), that is counted on its own line and
not in either score. Near misses are a guide, not a verdict: catalogers haven't yet said
which of them they would accept.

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
from typing import Any, cast

from metablue_vocab.search import VocabDatabase
from metablue_vocab.text import heading_parts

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


@dataclass(frozen=True)
class Neighbour:
    """A heading one step from one of LC's, by a link its vocabulary records."""

    uri: str
    wording: str
    link: str  # broader, narrower, or main (the main heading of a pre-combined heading)


def _depth_counts() -> dict[int, int]:
    return dict.fromkeys(DEPTHS, 0)


@dataclass
class Tally:
    books: int = 0
    targets: int = 0
    found: dict[int, int] = field(default_factory=_depth_counts)
    # Not found, but a heading directly broader or narrower was (the near misses)
    near: dict[int, int] = field(default_factory=_depth_counts)
    # Neither, but the main heading of LC's pre-combined heading was; in no score
    main_only: dict[int, int] = field(default_factory=_depth_counts)

    def share(self, depth: int) -> float:
        """The strict score: LC's own heading found."""
        return self.found[depth] / self.targets if self.targets else 0.0

    def share_with_near(self, depth: int) -> float:
        """The score with near misses: LC's heading, or one directly broader or narrower."""
        hits = self.found[depth] + self.near[depth]
        return hits / self.targets if self.targets else 0.0


@dataclass
class Miss:
    book: str
    kind: str
    lc_wording: str
    wording: str
    uri: str
    best_rank: int | None  # its best place beyond the deepest depth, if seen at all


@dataclass
class NearMiss:
    """One of LC's headings not in the top 5, with a neighbour of it that was."""

    book: str
    kind: str
    lc_wording: str
    wording: str
    uri: str
    found_wording: str
    found_uri: str
    link: str  # how the heading found relates to LC's: broader, narrower or main
    rank: int  # the found heading's best place in its own shortlist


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
    near_misses: list[NearMiss]  # pooled, at the first depth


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


def neighbours(vocab: VocabDatabase, uri: str, vocabulary: str) -> list[Neighbour]:
    """Current headings one step from this one: its broader headings, the headings that
    list it as broader, and, if it is pre-combined, its main heading. Each appears once,
    under the first of those it is."""
    detail = vocab.heading(uri)
    if detail is None:
        return []
    found: dict[str, Neighbour] = {}
    for relation in cast(list[dict[str, Any]], detail["relations"]):
        if relation["kind"] == "broader" and relation["target_status"] == "current":
            target = relation["target_uri"]
            found.setdefault(target, Neighbour(target, relation["target_label"], "broader"))
    for narrower in cast(list[dict[str, Any]], detail["narrower"]):
        found.setdefault(narrower["uri"], Neighbour(narrower["uri"], narrower["label"], "narrower"))
    parts = heading_parts(str(detail["label"]))
    if len(parts) > 1:
        for main_uri, _ in vocab.with_wording(parts[0], vocabulary):
            found.setdefault(main_uri, Neighbour(main_uri, parts[0], "main"))
    found.pop(uri, None)
    return list(found.values())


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
    near_misses: list[NearMiss] = []
    deepest = max(DEPTHS)
    nearby: dict[str, list[Neighbour]] = {}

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
                    own, near, main = _closest(target, ranks, nearby, vocab)
                    for depth in DEPTHS:
                        if own <= depth:
                            tally.found[depth] += 1
                        elif near is not None and near[1] <= depth:
                            tally.near[depth] += 1
                        elif main is not None and main[1] <= depth:
                            tally.main_only[depth] += 1
            if source == POOLED:
                for target in targets.values():
                    own, near, main = _closest(target, ranks, nearby, vocab)
                    best = near if near is not None and near[1] <= DEPTHS[0] else main
                    if own > DEPTHS[0] and best is not None and best[1] <= DEPTHS[0]:
                        neighbour, found_rank = best
                        near_misses.append(
                            NearMiss(
                                book["id"],
                                target.kind,
                                target.lc_wording,
                                target.wording,
                                target.uri,
                                neighbour.wording,
                                neighbour.uri,
                                neighbour.link,
                                found_rank,
                            )
                        )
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
        near_misses,
    )


def _closest(
    target: Target,
    ranks: dict[str, int],
    nearby: dict[str, list[Neighbour]],
    vocab: VocabDatabase,
) -> tuple[int, tuple[Neighbour, int] | None, tuple[Neighbour, int] | None]:
    """LC's heading's best place, and the best-placed broader or narrower heading and
    main heading with theirs (None if none was seen). Neighbours are remembered in nearby."""
    if target.uri not in nearby:
        nearby[target.uri] = neighbours(vocab, target.uri, target.vocabulary)
    unseen = max(DEPTHS) + 1
    near: tuple[Neighbour, int] | None = None
    main: tuple[Neighbour, int] | None = None
    for neighbour in nearby[target.uri]:
        rank = ranks.get(neighbour.uri, unseen)
        if rank > max(DEPTHS):
            continue
        if neighbour.link == "main":
            if main is None or rank < main[1]:
                main = (neighbour, rank)
        elif near is None or rank < near[1]:
            near = (neighbour, rank)
    return ranks.get(target.uri, unseen), near, main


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
        "Share of LC's headings in the top 5 / 10 / 20 of their shortlist. Strict: LC's own",
        "heading. With near misses: or one directly broader or narrower in its vocabulary.",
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
            strict = " / ".join(f"{tally.share(d):.0%}" for d in DEPTHS)
            with_near = " / ".join(f"{tally.share_with_near(d):.0%}" for d in DEPTHS)
            lines.append(
                f"    {kind:10} strict {strict}   with near misses {with_near}   of {tally.targets}"
            )
    pooled = result.by_source[POOLED].get("every kind")
    if pooled is not None:
        lines += [
            "",
            "Near misses are a guide, not a verdict: catalogers haven't yet said which of them",
            "they would accept. With every phrase pooled, a further "
            + " / ".join(str(pooled.main_only[d]) for d in DEPTHS)
            + " of LC's pre-combined headings",
            "had only their main heading found (in neither score).",
        ]
    shown = [n for n in result.near_misses if n.link != "main"][:_MISSES_SHOWN]
    if shown:
        lines += ["", f"Near misses in the top {DEPTHS[0]} with every phrase pooled (first few):"]
        for near in shown:
            lines.append(
                f"  {near.book} {near.kind}: {near.wording}; found {near.link} "
                f"{near.found_wording} (at {near.rank})"
            )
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


def choose_sources(books: list[dict[str, Any]], sources: list[str]) -> list[dict[str, Any]]:
    """The books with only these sources' phrases, so "all" pools just them."""
    chosen = set(sources)
    return [
        {**book, "phrases": {k: v for k, v in book["phrases"].items() if k in chosen}}
        for book in books
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Measure shortlist recall on LC's headings for real books."
    )
    parser.add_argument("database", type=Path)
    parser.add_argument("input", type=Path, help="the Cataloging Assistant's recall input")
    parser.add_argument(
        "--out", type=Path, help="where to save the JSON (default: measurements/ by the database)"
    )
    parser.add_argument(
        "--meaning", action="store_true", help="search with meaning search added (ADR 0008)"
    )
    parser.add_argument(
        "--sources",
        help="comma-separated phrase sources to read and pool (default: every source)",
    )
    args = parser.parse_args(argv)
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles default to an older encoding

    measured = datetime.now().astimezone()
    vocab = VocabDatabase(args.database, meaning=args.meaning)
    try:
        books = read_books(args.input)
        sources = (
            [s.strip() for s in args.sources.split(",") if s.strip()] if args.sources else None
        )
        if sources is not None:
            missing = sorted(set(sources) - {s for book in books for s in book["phrases"]})
            if missing:
                parser.error(f"no phrases from: {', '.join(missing)}")
            books = choose_sources(books, sources)
        result = measure(vocab, books)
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
        "meaning": args.meaning,
        "sources": sources,
        "depths": list(DEPTHS),
        **asdict(result),
    }
    out.write_text(json.dumps(saved, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"\nSaved {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
