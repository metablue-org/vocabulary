"""Each phrase's top results, for a tool that lets its model look before searching again.

    python -m metablue_vocab.results DATABASE INPUT OUT [--source model] [--meaning]

VOC #28 tests whether a model that sees what its first search found can pick closer
headings or search again with better wording. The model call belongs to the tool that has a
model connection; this project stays model-free. This writes what that tool shows its model.

INPUT is the recall check's input (see `metablue_vocab.recall`). For each book, OUT gets one
JSON line: the book's id and, for each phrase from SOURCE, its top results in the lists the
recall check scores: LCSH topics and places, LCGFT genre terms, and FAST places (where most
countries and cities are, since LC treats them as names):

    {"id": "...", "phrases": [{"phrase": "...", "results": [
        {"vocabulary": "lcsh", "category": "topical", "rank": 1, "label": "...",
         "uri": "...", "matched_on": "exact", "scope_note": "Here are entered ..."}]}]}

`scope_note` is the heading's scope note (680) in its LCSH, LCGFT or FAST entry, or null.
LC's own headings for the book are never written, so nothing here gives away the answer.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any, cast

from metablue_vocab.recall import read_books
from metablue_vocab.search import VocabDatabase

PER_LIST = 5
# The lists the recall check scores. FAST topics come from LCSH's, and names aren't scored.
LISTS = frozenset(
    {("lcsh", "topical"), ("lcsh", "geographic"), ("lcgft", "genre_form"), ("fast", "geographic")}
)
_SCOPE_NOTE = "680"


def scope_note(vocab: VocabDatabase, uri: str, notes: dict[str, str | None]) -> str | None:
    """The heading's first scope note, or None. Notes are remembered in notes."""
    if uri not in notes:
        detail = vocab.heading(uri)
        found = [
            str(note["text"])
            for note in cast(list[dict[str, Any]], detail["notes"] if detail else [])
            if note["marc_tag"] == _SCOPE_NOTE
        ]
        notes[uri] = found[0] if found else None
    return notes[uri]


def phrase_results(
    vocab: VocabDatabase, phrase: str, notes: dict[str, str | None], per_list: int = PER_LIST
) -> list[dict[str, Any]]:
    """A phrase's top results in each list the recall check scores."""
    results = []
    found = vocab.search(
        phrase,
        per_category=per_list,
        categories={category for _, category in LISTS},
        vocabularies={vocabulary for vocabulary, _ in LISTS},
    )
    for candidate in found:
        if (candidate.vocabulary, candidate.category) not in LISTS:
            continue
        results.append(
            {
                "vocabulary": candidate.vocabulary,
                "category": candidate.category,
                "rank": candidate.rank,
                "label": candidate.label,
                "uri": candidate.uri,
                "matched_on": candidate.matched_on,
                "scope_note": scope_note(vocab, candidate.uri, notes),
            }
        )
    return results


def first_results(
    vocab: VocabDatabase, books: list[dict[str, Any]], source: str, per_list: int = PER_LIST
) -> list[dict[str, Any]]:
    """For each book with phrases from source, each phrase's top results."""
    notes: dict[str, str | None] = {}
    rows = []
    for book in books:
        phrases = book["phrases"].get(source) or []
        if not phrases:
            continue
        rows.append(
            {
                "id": book["id"],
                "phrases": [
                    {"phrase": p, "results": phrase_results(vocab, p, notes, per_list)}
                    for p in phrases
                ],
            }
        )
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Write each phrase's top results, for a model to see before searching again."
    )
    parser.add_argument("database", type=Path)
    parser.add_argument("input", type=Path, help="the recall check's input")
    parser.add_argument("out", type=Path, help="where to write the results (JSON lines)")
    parser.add_argument(
        "--source", default="model", help="which phrases to search (default: model)"
    )
    parser.add_argument(
        "--per-list", type=int, default=PER_LIST, help="results per list (default 5)"
    )
    parser.add_argument(
        "--meaning", action="store_true", help="search with meaning search added (ADR 0008)"
    )
    args = parser.parse_args(argv)
    with VocabDatabase(args.database, meaning=args.meaning) as vocab:
        rows = first_results(vocab, read_books(args.input), args.source, args.per_list)
        snapshot = vocab.snapshot_date
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    searched = sum(len(row["phrases"]) for row in rows)
    how = "word and meaning search" if args.meaning else "word search"
    print(
        f"Wrote the top results of {searched} phrases from {len(rows)} books "
        f"({how}, snapshot {snapshot}) to {args.out}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
