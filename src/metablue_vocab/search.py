"""Word search over the vocabulary database.

    python -m metablue_vocab.search DATABASE "urban planning"

Give it short topic phrases, not paragraphs. Results are the best few in each
vocabulary and category, so topical headings can't crowd out places or names, and
one vocabulary can't crowd out another. Exact matches come
first. Heading matches and alternate-form matches are ranked separately and then
combined by rank, so there are no scores to tune. Only current headings are returned,
and never LC's subdivision records, which aren't headings on their own.
"""

import argparse
import io
import sqlite3
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from metablue_vocab.schema import SCHEMA_VERSION
from metablue_vocab.text import fts_query, label_key

# The usual constant for reciprocal rank fusion (Cormack et al., 2009).
_RRF_K = 60
# How deep each ranked list goes before they are combined. Fixed, so asking for
# fewer results only cuts the end of the list and never reorders it.
_POOL = 50

# Ties on text score go to the heading that catalogers use more.
_LABEL_SEARCH = """
WITH hits AS MATERIALIZED (
    SELECT rowid AS id, rank AS score FROM heading_fts WHERE heading_fts MATCH ?
)
SELECT id, position, matched FROM (
    SELECT h.id, h.label AS matched,
           row_number() OVER (
               PARTITION BY h.vocabulary, h.category
               ORDER BY hits.score, coalesce(h.usage_wc, 0) DESC, h.id
           ) AS position
    FROM hits JOIN headings h ON h.id = hits.id
) WHERE position <= ?
"""
_VARIANT_SEARCH = """
WITH hits AS MATERIALIZED (
    SELECT rowid AS id, rank AS score FROM variant_fts WHERE variant_fts MATCH ?
),
best AS (
    SELECT v.heading_id, v.label AS matched, min(hits.score) AS score
    FROM hits JOIN variants v ON v.id = hits.id
    GROUP BY v.heading_id
)
SELECT id, position, matched FROM (
    SELECT h.id, best.matched,
           row_number() OVER (
               PARTITION BY h.vocabulary, h.category
               ORDER BY best.score, coalesce(h.usage_wc, 0) DESC, h.id
           ) AS position
    FROM best JOIN headings h ON h.id = best.heading_id
) WHERE position <= ?
"""
_EXACT_SEARCH = """
SELECT h.id, 0 AS tier, h.label AS matched
FROM headings h
WHERE h.label_key = ? AND h.status = 'current' AND h.form != 'subdivision'
UNION ALL
SELECT h.id, 1, v.label
FROM variants v JOIN headings h ON h.id = v.heading_id
WHERE v.label_key = ? AND h.status = 'current' AND h.form != 'subdivision'
ORDER BY 2
"""


@dataclass(frozen=True)
class Candidate:
    uri: str
    vocabulary: str
    category: str
    label: str
    matched_on: str  # exact, label or variant
    matched_text: str
    score: float
    usage_wc: int | None


class VocabDatabase:
    def __init__(self, path: Path) -> None:
        if not path.is_file():
            raise FileNotFoundError(f"no vocabulary database at {path}")
        self._db = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        self._db.row_factory = sqlite3.Row
        # Let SQLite map the file into memory and keep more of it cached. A broad search
        # touches tens of thousands of rows, and this cuts that time by about a third.
        self._db.execute("PRAGMA mmap_size = 2000000000")
        self._db.execute("PRAGMA cache_size = -100000")  # about 100 MB
        found = self._snapshot("schema_version")
        if found != str(SCHEMA_VERSION):
            self._db.close()
            raise ValueError(
                f"{path} uses layout {found}, but this code reads {SCHEMA_VERSION}. Rebuild it."
            )
        self.snapshot_date = self._snapshot("snapshot_date")

    def close(self) -> None:
        self._db.close()

    def _snapshot(self, key: str) -> str:
        row = self._db.execute("SELECT value FROM snapshot WHERE key = ?", (key,)).fetchone()
        return str(row["value"]) if row else ""

    def notices(self) -> list[str]:
        """License notices that must be shown with this data."""
        rows = self._db.execute("SELECT DISTINCT license_notice FROM sources ORDER BY 1")
        return [row["license_notice"] for row in rows]

    def search(
        self, phrase: str, per_category: int = 5, categories: set[str] | None = None
    ) -> list[Candidate]:
        query = fts_query(phrase)
        if query is None or per_category < 1:
            return []
        scores: dict[int, float] = {}
        matched: dict[int, tuple[str, str]] = {}  # id -> (how it matched, the text)
        best_position: dict[int, int] = {}
        for kind, sql in (("label", _LABEL_SEARCH), ("variant", _VARIANT_SEARCH)):
            for row in self._db.execute(sql, (query, max(_POOL, per_category))):
                heading_id, position = row["id"], row["position"]
                scores[heading_id] = scores.get(heading_id, 0.0) + 1 / (_RRF_K + position)
                if position < best_position.get(heading_id, position + 1):
                    best_position[heading_id] = position
                    matched[heading_id] = (kind, row["matched"])

        exact: dict[int, int] = {}  # id -> 0 for the heading itself, 1 for an alternate form
        key = label_key(phrase)
        for row in self._db.execute(_EXACT_SEARCH, (key, key)):
            if row["id"] not in exact:
                exact[row["id"]] = row["tier"]
                matched[row["id"]] = ("exact", row["matched"])
                scores.setdefault(row["id"], 0.0)

        rows: list[tuple[int, sqlite3.Row]] = []
        for heading_id in scores:
            row = self._db.execute(
                "SELECT uri, vocabulary, category, label, usage_wc FROM headings WHERE id = ?",
                (heading_id,),
            ).fetchone()
            if categories is None or row["category"] in categories:
                rows.append((heading_id, row))
        rows.sort(
            key=lambda pair: (
                pair[1]["vocabulary"],
                pair[1]["category"],
                exact.get(pair[0], 2),
                -scores[pair[0]],
                -(pair[1]["usage_wc"] or 0),
                pair[0],
            )
        )

        results: list[Candidate] = []
        taken: dict[tuple[str, str], int] = {}
        for heading_id, row in rows:
            category = row["category"]
            group = (row["vocabulary"], category)
            if taken.get(group, 0) >= per_category:
                continue
            taken[group] = taken.get(group, 0) + 1
            kind, text = matched[heading_id]
            results.append(
                Candidate(
                    row["uri"],
                    row["vocabulary"],
                    category,
                    row["label"],
                    kind,
                    text,
                    scores[heading_id],
                    row["usage_wc"],
                )
            )
        return results

    def _rows(self, sql: str, values: Sequence[object]) -> list[dict[str, object]]:
        return [dict(row) for row in self._db.execute(sql, values)]

    def heading(self, uri: str) -> dict[str, object] | None:
        """Everything stored about one heading, including deleted ones and what replaced them.

        This is also how a link is checked: only a URI whose status is "current" may be used,
        and a heading whose form is "subdivision" only ever follows another heading.
        None means it isn't in the vocabulary. "conflict" means the source gave it to two
        different headings; the other one is listed under "conflicts". Each relation
        carries its target's status too (None if the target isn't in the vocabulary),
        so a deleted broader term can't pass for a current one.
        """
        row = self._db.execute("SELECT * FROM headings WHERE uri = ?", (uri,)).fetchone()
        if row is None:
            return None
        key = (row["id"],)
        detail: dict[str, object] = dict(row)
        detail["variants"] = self._rows(
            "SELECT label, kind, uri FROM variants WHERE heading_id = ? ORDER BY id", key
        )
        detail["relations"] = self._rows(
            "SELECT r.kind, coalesce(t.uri, r.target_uri) AS target_uri, "
            "CASE WHEN t.status IS NULL OR t.status = 'conflict' THEN r.target_label "
            "ELSE t.label END AS target_label, t.status AS target_status, r.position "
            "FROM relations r LEFT JOIN headings t ON t.id = r.target_id "
            "WHERE r.heading_id = ? ORDER BY r.kind, r.position, r.rowid",
            key,
        )
        # Records only list broader terms; narrower ones are those links read backwards.
        detail["narrower"] = self._rows(
            "SELECT h.uri, h.label FROM relations r JOIN headings h ON h.id = r.heading_id "
            "WHERE r.target_id = ? AND r.kind = 'broader' AND h.status = 'current' "
            "ORDER BY h.label",
            key,
        )
        detail["lc_links"] = self._rows(
            "SELECT vocabulary, lc_id, uri, label, marc_tag FROM lc_links WHERE heading_id = ?",
            key,
        )
        detail["external_links"] = self._rows(
            "SELECT source, url, label, relation FROM external_links WHERE heading_id = ?", key
        )
        detail["conflicts"] = self._rows(
            "SELECT category, label FROM id_conflicts WHERE uri = ?", (uri,)
        )
        detail["notes"] = self._rows("SELECT marc_tag, text FROM notes WHERE heading_id = ?", key)
        detail["codes"] = self._rows("SELECT scheme, code FROM codes WHERE heading_id = ?", key)
        detail["class_numbers"] = self._rows(
            "SELECT c.start, c.end, c.caption, c.outline_code, l.path AS outline_path "
            "FROM class_numbers c LEFT JOIN lcc_ranges l ON l.code = c.outline_code "
            "WHERE c.heading_id = ?",
            key,
        )
        return detail


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Search the local vocabulary database.")
    parser.add_argument("database", type=Path)
    parser.add_argument("phrase")
    parser.add_argument("--per-category", type=int, default=3)
    args = parser.parse_args(argv)

    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles default to an older encoding
    vocab = VocabDatabase(args.database)
    try:
        for hit in vocab.search(args.phrase, args.per_category):
            via = "" if hit.matched_text == hit.label else f'  (via "{hit.matched_text}")'
            print(f"{hit.category:13} {hit.matched_on:7} {hit.label}{via}  {hit.uri}")
        print()
        for notice in vocab.notices():
            print(notice)
    finally:
        vocab.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
