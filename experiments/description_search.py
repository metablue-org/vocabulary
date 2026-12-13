"""Experiment for VOC #10: do generated descriptions help search find LC's headings?

Not part of the package. It reads descriptions written by `descriptions/describe.py`
(ADR 0010) and needs the meaning add-on (numpy and tokenizers, in the dev group):

    uv run python experiments/description_search.py DATABASE INPUT WORK \
        [--sources title,summary,model] [--out JSON]

WORK is the folder `describe.py` wrote: every `*.descriptions.jsonl` in it is read, and
headings marked thin are left out. INPUT is the recall check's input.

**Setups.** In LCSH topics and places and LCGFT genre terms (descriptions cover only LCSH and
LCGFT; FAST places are searched as before):
- word: the package's word search (the Phase 1 result).
- word+descriptions: word search, plus a word search of the descriptions, mixed in the way
  meaning search is (ADR 0008): exact and main-heading matches stay first, the rest are
  ordered by reciprocal rank fusion.
- meaning: word and meaning search combined (ADR 0008, the 0.2.0 add-on).
- meaning+descriptions: the same, with each description as one more wording of its heading
  in the meaning layer. A heading is as close as its closest wording.

**A caution.** Only the sample's headings have descriptions, so the test can't show a
heading rising from outside every list through its own description. The sample takes LC's
headings and the headings they compete with, so the comparison is fair among those.
"""

import argparse
import io
import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

from metablue_vocab import recall
from metablue_vocab.meaning import MeaningIndex
from metablue_vocab.search import Candidate, VocabDatabase
from metablue_vocab.text import fts_query

SETUPS = ("word", "word+descriptions", "meaning", "meaning+descriptions")
GROUPS = (("lcsh", "topical"), ("lcsh", "geographic"), ("lcgft", "genre_form"))
DESCRIPTION = -2  # in place of a "used for" wording's id: the match was on the description


def read_descriptions(work: Path) -> dict[str, str]:
    """Each described heading's description, by identifier. The latest file wins."""
    found: dict[str, str] = {}
    for path in sorted(work.glob("*.descriptions.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if not row["thin"] and row["description"]:
                found[row["uri"]] = row["description"]
    return found


def heading_rows(database: Path, uris: dict[str, str]) -> list[tuple[int, str, str, str]]:
    """(heading id, vocabulary, category, description) for each described heading."""
    db = sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)
    try:
        rows = []
        for uri, text in uris.items():
            row = db.execute(
                "SELECT id, vocabulary, category FROM headings WHERE uri = ?", (uri,)
            ).fetchone()
            if row is not None and (row[1], row[2]) in GROUPS:
                rows.append((row[0], row[1], row[2], text))
        return rows
    finally:
        db.close()


class DescriptionWords:
    """A word search of the descriptions, shaped like the meaning index so the package's
    own mixing can use it."""

    def __init__(self, rows: list[tuple[int, str, str, str]]) -> None:
        self.db = sqlite3.connect(":memory:")
        self.db.execute(
            "CREATE VIRTUAL TABLE d USING fts5(text, grp UNINDEXED, "
            "tokenize='porter unicode61 remove_diacritics 2')"
        )
        self.db.executemany(
            "INSERT INTO d(rowid, text, grp) VALUES (?, ?, ?)",
            [(heading_id, text, f"{v}/{c}") for heading_id, v, c, text in rows],
        )
        self.groups = {group: (0, 0) for group in GROUPS}

    def closest(
        self, phrase: str, depth: int, groups: list[tuple[str, str]]
    ) -> dict[tuple[str, str], list[tuple[int, int]]]:
        query = fts_query(phrase)
        found: dict[tuple[str, str], list[tuple[int, int]]] = {}
        for vocabulary, category in groups:
            rows = (
                self.db.execute(
                    "SELECT rowid FROM d WHERE d MATCH ? AND grp = ? ORDER BY bm25(d) LIMIT ?",
                    (query, f"{vocabulary}/{category}", depth),
                ).fetchall()
                if query
                else []
            )
            found[vocabulary, category] = [(row[0], DESCRIPTION) for row in rows]
        return found


class DescribedMeaning:
    """The meaning index, with each description as one more wording of its heading."""

    def __init__(self, index: MeaningIndex, rows: list[tuple[int, str, str, str]]) -> None:
        self.index = index
        self.groups = index.groups
        self.extra: dict[tuple[str, str], tuple[np.ndarray, np.ndarray]] = {}
        for group in GROUPS:
            mine = [(heading_id, text) for heading_id, v, c, text in rows if (v, c) == group]
            if mine:
                vectors = index.model.encode([text for _, text in mine])
                ids = np.asarray([heading_id for heading_id, _ in mine], dtype=np.int64)
                self.extra[group] = (vectors, ids)

    def closest(
        self, phrase: str, depth: int, groups: list[tuple[str, str]]
    ) -> dict[tuple[str, str], list[tuple[int, int]]]:
        query = self.index.model.encode([phrase])[0]
        found: dict[tuple[str, str], list[tuple[int, int]]] = {}
        for group in groups:
            start, end = self.index.groups[group]
            scored: list[tuple[float, int, int]] = []
            if end > start and query.any():
                similarity = self.index.vectors[start:end] @ query
                reach = min(len(similarity), depth * 8)
                for i in np.argpartition(-similarity, reach - 1)[:reach]:
                    scored.append(
                        (
                            float(similarity[i]),
                            int(self.index.heading_ids[start + i]),
                            int(self.index.variant_ids[start + i]),
                        )
                    )
            if group in self.extra and query.any():
                vectors, ids = self.extra[group]
                similarity = vectors @ query
                for i in np.argsort(-similarity)[: depth * 8]:
                    scored.append((float(similarity[i]), int(ids[i]), DESCRIPTION))
            scored.sort(key=lambda s: -s[0])
            seen: set[int] = set()
            closest: list[tuple[int, int]] = []
            for _, heading_id, variant_id in scored:
                if heading_id not in seen:
                    seen.add(heading_id)
                    closest.append((heading_id, variant_id))
                if len(closest) == depth:
                    break
            found[group] = closest
        return found


class Setup(VocabDatabase):
    def __init__(self, database: Path, setup: str, rows: list[tuple[int, str, str, str]]) -> None:
        super().__init__(database, meaning=setup.startswith("meaning"))
        self.words = DescriptionWords(rows) if setup == "word+descriptions" else None
        if setup == "meaning+descriptions" and self._meaning is not None:
            self.described = DescribedMeaning(self._meaning, rows)
        else:
            self.described = None

    def search(
        self,
        phrase: str,
        per_category: int = 5,
        categories: set[str] | None = None,
        vocabularies: set[str] | None = None,
    ) -> list[Candidate]:
        found = self._word_search(phrase, per_category, categories, vocabularies)
        if per_category < 1 or not phrase.strip():
            return found
        if self.words is not None:
            return self._with_meaning(
                self.words, phrase, per_category, found, categories, vocabularies
            )
        index = self.described or self._meaning
        if index is None:
            return found
        return self._with_meaning(index, phrase, per_category, found, categories, vocabularies)


def summary(result: recall.Recall) -> dict[str, Any]:
    tally = result.by_source[recall.POOLED]["every kind"]
    return {
        "targets": tally.targets,
        "found": dict(tally.found),
        "near": dict(tally.near),
        "share": {d: round(tally.share(d), 3) for d in recall.DEPTHS},
        "share_with_near": {d: round(tally.share_with_near(d), 3) for d in recall.DEPTHS},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Do descriptions help search? (VOC #10)")
    parser.add_argument("database", type=Path)
    parser.add_argument("input", type=Path)
    parser.add_argument("work", type=Path)
    parser.add_argument("--sources", default="title,summary,model")
    parser.add_argument("--setups", default=",".join(SETUPS))
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    descriptions = read_descriptions(args.work)
    rows = heading_rows(args.database, descriptions)
    print(f"{len(rows):,} described headings in LCSH topics and places and LCGFT.")
    sources = [s.strip() for s in args.sources.split(",") if s.strip()]
    books = recall.choose_sources(recall.read_books(args.input), sources)
    results: dict[str, Any] = {}
    for setup in [s.strip() for s in args.setups.split(",") if s.strip()]:
        vocab = Setup(args.database, setup, rows)
        try:
            result = recall.measure(vocab, books)
        finally:
            vocab.close()
        results[setup] = summary(result)
        found = results[setup]
        print(
            f"{setup:22} top 5 {found['found'][5]}/{found['targets']} "
            f"({found['share'][5]:.0%}), top 10 {found['share'][10]:.0%}, "
            f"top 20 {found['share'][20]:.0%}, top 5 with near misses "
            f"{found['share_with_near'][5]:.0%}",
            flush=True,
        )
    measured = datetime.now().astimezone()
    out = args.out or args.work / f"search-{measured:%Y-%m-%d-%H%M%S}.json"
    out.write_text(
        json.dumps(
            {
                "measured": measured.isoformat(timespec="seconds"),
                "database": args.database.name,
                "sources": sources,
                "described": len(rows),
                "results": results,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"Saved {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
