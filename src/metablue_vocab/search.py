"""Word search over the vocabulary database.

    python -m metablue_vocab.search DATABASE "urban planning"

Give it short topic phrases, not paragraphs. Results come as a shortlist for each
vocabulary and category (ADR 0005), because a cataloger picks several LCSH headings,
one or two LCGFT terms and so on, each from its own list. Topical headings can't crowd
out places, and one vocabulary can't crowd out another.

Inside a shortlist, exact matches come first, then headings with every word of the
phrase, then the rest. Heading matches and alternate-form matches are ranked separately
and then combined by rank, so there are no scores to tune. Only current headings are
returned, and never LC's subdivision records, which aren't headings on their own.

In the big shortlists, headings whose only link to the phrase is one very common word,
like "States", are skipped, unless their exact wording is part of the phrase (ADR 0006).
They almost never make a shortlist, and scoring tens of thousands of them made search
slow. Small shortlists, like genre terms, are never narrowed: "Family histories" is a
good genre term for a book about the Bowring family, though "family" is its only link.

A phrase that is the exact wording of a deleted heading finds what replaced it, marked
"replaced" and ranked just after exact matches. That is how an old heading copied from
an existing record leads to the current one.

A phrase written as LC builds headings, a main heading and subdivisions joined by double
dashes ("Ghosts -- Minnesota"), is matched exactly with or without spaces around the
dashes. If no heading has the whole wording, its main heading ("Ghosts"), with as many
of the subdivisions as an established heading has, comes next, marked "main", ahead of
headings that merely share words (ADR 0007).

Meaning-based search is an optional add-on (ADR 0008). A tool that opens the database
with meaning=True, after installing metablue-vocabulary[meaning] and preparing the
snapshot (python -m metablue_vocab.meaning DATABASE), also gets headings worded
differently from the phrase. In the shortlists it covers, exact and main-heading matches
stay first; the rest are ordered by combining their places in the word and meaning lists.
A heading found only by meaning is marked "meaning".
"""

import argparse
import io
import json
import sqlite3
import sys
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Self

from metablue_vocab.schema import SCHEMA_VERSION
from metablue_vocab.text import (
    fts_query,
    heading_parts,
    label_key,
    narrowed_query,
    search_words,
    word_runs,
)

if TYPE_CHECKING:
    from metablue_vocab.meaning import MeaningIndex

# Where headings with no exact match on the phrase or its main heading are sorted.
_NO_TIER = 1_000_000
# The usual constant for reciprocal rank fusion (Cormack et al., 2009).
_RRF_K = 60
# How deep each ranked list goes before they are combined. Fixed, so asking for
# fewer results only cuts the end of the list and never reorders it.
_POOL = 50
# Word-search matches that stay first in a shortlist meaning search covers (ADR 0008)
_KEPT_FIRST = {"exact", "main", "replaced"}

# A word in more than this many headings is common (ADR 0006). Below it sit the big
# country names (Germany has about 18,800), so place shortlists keep them.
_COMMON_WORD = 20_000
# Runs of words this long or shorter are looked up by exact wording, so a heading that is
# part of the phrase is never skipped. Whole phrases are matched exactly anyway.
_LONGEST_RUN = 8
# A shortlist with fewer headings than this is small and is never narrowed. Genre terms,
# time periods, events and meetings are small; topics, places and most names are not.
_SMALL_SHORTLIST = 10_000
# How many word counts to remember before starting over, so a long-running tool
# doesn't keep every word it has ever seen.
_COUNTS_REMEMBERED = 10_000
_COUNT_UP_TO = "SELECT count(*) FROM (SELECT 1 FROM heading_fts WHERE heading_fts MATCH ? LIMIT ?)"

# The order shortlists come back in (ADR 0005). It keeps the output predictable; it
# doesn't rank one vocabulary above another.
VOCABULARY_ORDER = ("lcsh", "lcgft", "fast")
CATEGORY_ORDER = (
    "topical",
    "geographic",
    "genre_form",
    "chronological",
    "event",
    "personal",
    "corporate",
    "meeting",
    "title",
)

# Ties on text score go to the heading that catalogers use more.
_LABEL_SEARCH = """
WITH hits AS MATERIALIZED ({hits})
SELECT id, position, matched FROM (
    SELECT h.id, h.label AS matched,
           row_number() OVER (
               PARTITION BY h.vocabulary, h.category
               ORDER BY hits.score, coalesce(h.usage_wc, 0) DESC, h.id
           ) AS position
    FROM hits JOIN headings h ON h.id = hits.id
) WHERE position <= :pool
"""
_VARIANT_SEARCH = """
WITH hits AS MATERIALIZED ({hits}),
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
) WHERE position <= :pool
"""
# Counts a shortlist's headings, stopping just past the line for small ones.
_LIST_SIZE_UP_TO = """
SELECT count(*) FROM (SELECT 1 FROM headings WHERE vocabulary = ? AND category = ? LIMIT ?)
"""
_SMALL_LISTS = """
CREATE TEMP TABLE small_heading_fts (id INTEGER PRIMARY KEY);
CREATE TEMP TABLE small_variant_fts (id INTEGER PRIMARY KEY);
"""
_LIST_HEADINGS = """
INSERT INTO temp.small_heading_fts
SELECT id FROM headings WHERE vocabulary = ? AND category = ?
"""
_LIST_VARIANTS = """
INSERT INTO temp.small_variant_fts
SELECT v.id FROM headings h JOIN variants v ON v.heading_id = h.id
WHERE h.vocabulary = ? AND h.category = ?
"""

# Every match, scored over all of the phrase's words.
_ALL_HITS = "SELECT rowid AS id, rank AS score FROM {index} WHERE {index} MATCH :query"
# The same matches and scores, kept only if they match the narrowed query, are in the
# list of exact runs or belong to a small shortlist (listed in a temporary table, in
# memory, made once per opening). The + stops SQLite handing each kept id back to the
# full-text index, which would run the whole search again for every one.
_KEPT_HITS = """
SELECT rowid AS id, rank AS score FROM {index} WHERE {index} MATCH :query
AND (
    +rowid IN (
        SELECT rowid FROM {index} WHERE {index} MATCH :narrowed
        UNION SELECT value FROM json_each(:kept)
    )
    OR +rowid IN (SELECT id FROM temp.small_{index})
)"""
_SEARCHES = {
    (kind, narrowed): template.format(hits=hits.format(index=index))
    for kind, template, index in (
        ("label", _LABEL_SEARCH, "heading_fts"),
        ("variant", _VARIANT_SEARCH, "variant_fts"),
    )
    for narrowed, hits in ((False, _ALL_HITS), (True, _KEPT_HITS))
}
# Headings whose exact wording, or one of whose alternate forms, is one of these runs.
_RUN_HEADINGS = """
SELECT id FROM headings WHERE label_key IN (SELECT value FROM json_each(:runs))
UNION
SELECT heading_id FROM variants WHERE label_key IN (SELECT value FROM json_each(:runs))
"""
# All the alternate forms of these headings.
_THEIR_VARIANTS = "SELECT id FROM variants WHERE heading_id IN (SELECT value FROM json_each(?))"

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
# Deleted headings with exactly this wording, on the heading or an alternate form.
_DELETED_EXACT = """
SELECT h.id, h.label AS matched FROM headings h
WHERE h.label_key = ? AND h.status = 'deleted'
UNION
SELECT h.id, h.label FROM variants v JOIN headings h ON h.id = v.heading_id
WHERE v.label_key = ? AND h.status = 'deleted'
"""
_REPLACED_BY = """
SELECT t.id, t.status, t.form FROM relations r JOIN headings t ON t.id = r.target_id
WHERE r.heading_id = ? AND r.kind = 'replaced_by'
"""
# A replacement can itself have been deleted and replaced. Chains in the sources are
# short; this stops a loop in bad data.
_MAX_REPLACEMENT_STEPS = 5
# Headings worded exactly so, and places LC writes so (for with_wording).
_WORDED = """
SELECT uri FROM headings
WHERE vocabulary = ? AND label_key = ? AND status = 'current' AND form != 'subdivision'
ORDER BY id
"""
_LC_FORM = """
SELECT DISTINCT h.uri FROM variants v JOIN headings h ON h.id = v.heading_id
WHERE h.vocabulary = ? AND v.label_key = ? AND v.kind IN ('lc_form', 'geographic_subdivision')
  AND h.status = 'current' AND h.form != 'subdivision'
ORDER BY h.uri
"""

# Headings that have every word of the phrase, on the heading or an alternate form.
_EVERY_WORD_LABEL = "SELECT rowid FROM heading_fts WHERE heading_fts MATCH ?"
_EVERY_WORD_VARIANT = """
SELECT v.heading_id FROM variant_fts JOIN variants v ON v.id = variant_fts.rowid
WHERE variant_fts MATCH ?
"""


def shortlist_order(vocabulary: str, category: str) -> tuple[int, str, int, str]:
    """Where a shortlist comes in the results. Anything not listed comes last, by name."""

    def place(order: tuple[str, ...], value: str) -> tuple[int, str]:
        return (order.index(value), "") if value in order else (len(order), value)

    return (*place(VOCABULARY_ORDER, vocabulary), *place(CATEGORY_ORDER, category))


@dataclass(frozen=True)
class Candidate:
    uri: str
    vocabulary: str
    category: str
    label: str
    matched_on: str  # exact, main (ADR 0007), replaced, label, variant or meaning (ADR 0008)
    matched_text: str
    score: float
    usage_wc: int | None
    rank: int  # its place in its vocabulary and category's shortlist; 1 is best


class VocabDatabase:
    def __init__(self, path: Path, meaning: bool = False) -> None:
        """Open a snapshot. meaning=True adds meaning-based search (ADR 0008), which needs
        the add-on installed and the snapshot prepared for it, and raises an error saying
        how to fix it if either is missing."""
        if not path.is_file():
            raise FileNotFoundError(f"no vocabulary database at {path}")
        self._db = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        self._db.row_factory = sqlite3.Row
        # Let SQLite map the file into memory and keep more of it cached. A broad search
        # touches tens of thousands of rows, and this cuts that time by about a third.
        self._db.execute("PRAGMA mmap_size = 2000000000")
        self._db.execute("PRAGMA cache_size = -100000")  # about 100 MB
        # Temporary tables and sorts stay in memory (ADR 0006 lists small shortlists in one).
        self._db.execute("PRAGMA temp_store = MEMORY")
        found = self._snapshot("schema_version")
        if found != str(SCHEMA_VERSION):
            self._db.close()
            raise ValueError(
                f"{path} uses layout {found}, but this code reads {SCHEMA_VERSION}. Rebuild it."
            )
        self.snapshot_date = self._snapshot("snapshot_date")
        self._word_counts: dict[str, int] = {}
        self._small_listed = False  # the small shortlists are listed when first needed
        self._meaning: MeaningIndex | None = None
        if meaning:
            try:
                from metablue_vocab import meaning as add_on
            except ImportError as error:
                self._db.close()
                raise ImportError(
                    'meaning search needs the add-on: pip install "metablue-vocabulary[meaning]"'
                ) from error
            try:
                self._meaning = add_on.MeaningIndex(path, self.snapshot_date)
            except (OSError, ValueError):
                self._db.close()
                raise

    def close(self) -> None:
        self._db.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _snapshot(self, key: str) -> str:
        row = self._db.execute("SELECT value FROM snapshot WHERE key = ?", (key,)).fetchone()
        return str(row["value"]) if row else ""

    def notices(self) -> list[str]:
        """License notices that must be shown with this data."""
        rows = self._db.execute("SELECT DISTINCT license_notice FROM sources ORDER BY 1")
        notices = [row["license_notice"] for row in rows]
        if self._meaning is not None:
            notices.append(self._meaning.notice)
        return notices

    def search(
        self,
        phrase: str,
        per_category: int = 5,
        categories: set[str] | None = None,
        vocabularies: set[str] | None = None,
    ) -> list[Candidate]:
        """The best few headings in each vocabulary and category, one shortlist after another.

        Narrow it with categories (such as {"topical", "geographic"}) or vocabularies
        (such as {"lcsh", "lcgft"}). A result's rank is its place in its own shortlist,
        not a score to compare across vocabularies.
        """
        found = self._word_search(phrase, per_category, categories, vocabularies)
        if self._meaning is None or per_category < 1 or not phrase.strip():
            return found
        return self._with_meaning(
            self._meaning, phrase, per_category, found, categories, vocabularies
        )

    def _with_meaning(
        self,
        index: "MeaningIndex",
        phrase: str,
        per_category: int,
        found: list[Candidate],
        categories: set[str] | None,
        vocabularies: set[str] | None,
    ) -> list[Candidate]:
        """Word search's results, with meaning search mixed into the shortlists it covers
        (ADR 0008)."""
        covered = [
            (vocabulary, category)
            for vocabulary, category in index.groups
            if (categories is None or category in categories)
            and (vocabularies is None or vocabulary in vocabularies)
        ]
        closest = index.closest(phrase, per_category, covered)
        results = [c for c in found if (c.vocabulary, c.category) not in closest]
        for group, near in closest.items():
            by_word = [c for c in found if (c.vocabulary, c.category) == group]
            word_rank = {c.uri: c.rank for c in by_word}
            scores = {c.uri: 1 / (_RRF_K + c.rank) for c in by_word}
            new: dict[str, Candidate] = {}
            for rank, (heading_id, variant_id) in enumerate(near, start=1):
                row = self._db.execute(
                    "SELECT uri, vocabulary, category, label, usage_wc FROM headings WHERE id = ?",
                    (heading_id,),
                ).fetchone()
                scores[row["uri"]] = scores.get(row["uri"], 0.0) + 1 / (_RRF_K + rank)
                if row["uri"] not in word_rank:
                    text = row["label"]
                    if variant_id >= 0:
                        text = self._db.execute(
                            "SELECT label FROM variants WHERE id = ?", (variant_id,)
                        ).fetchone()["label"]
                    new[row["uri"]] = Candidate(
                        row["uri"],
                        row["vocabulary"],
                        row["category"],
                        row["label"],
                        "meaning",
                        text,
                        0.0,
                        row["usage_wc"],
                        0,
                    )
            first = [c.uri for c in by_word if c.matched_on in _KEPT_FIRST]
            rest = sorted(
                (uri for uri in scores if uri not in first),
                key=lambda uri: (-scores[uri], word_rank.get(uri, per_category + 1), uri),
            )
            candidates = {c.uri: c for c in by_word} | new
            for rank, uri in enumerate([*first, *rest][:per_category], start=1):
                results.append(replace(candidates[uri], score=scores[uri], rank=rank))
        results.sort(key=lambda c: (shortlist_order(c.vocabulary, c.category), c.rank))
        return results

    def _word_search(
        self,
        phrase: str,
        per_category: int,
        categories: set[str] | None,
        vocabularies: set[str] | None,
    ) -> list[Candidate]:
        query = fts_query(phrase)
        if query is None or per_category < 1:
            return []
        values: dict[str, object] = {"query": query, "pool": max(_POOL, per_category)}
        words = search_words(phrase)
        common = {word for word in words if self._is_common(word)} if len(words) > 1 else set()
        scores: dict[int, float] = {}
        matched: dict[int, tuple[str, str]] = {}  # id -> (how it matched, the text)
        best_position: dict[int, int] = {}
        if common:
            values["narrowed"] = narrowed_query(words, common)
            kept = self._exact_runs(phrase)
            self._list_small_shortlists()
        for kind in ("label", "variant"):
            if common:
                values["kept"] = json.dumps(kept[kind])
            for row in self._db.execute(_SEARCHES[kind, bool(common)], values):
                heading_id, position = row["id"], row["position"]
                scores[heading_id] = scores.get(heading_id, 0.0) + 1 / (_RRF_K + position)
                if position < best_position.get(heading_id, position + 1):
                    best_position[heading_id] = position
                    matched[heading_id] = (kind, row["matched"])

        # id -> 0 for an exact match on the heading, 1 on an alternate form, 2 for the
        # replacement of a deleted heading with this exact wording. Then the same three
        # for the phrase's main heading, with one subdivision fewer each time (ADR 0007).
        # Others come after.
        tier: dict[int, int] = {}
        parts = heading_parts(phrase)
        wordings = ["--".join(parts[:n]) for n in range(len(parts), 0, -1)] or [phrase]
        for step, wording in enumerate(wordings):
            how = "exact" if step == 0 else "main"
            key = label_key(wording)
            for row in self._db.execute(_EXACT_SEARCH, (key, key)):
                if row["id"] not in tier:
                    tier[row["id"]] = 3 * step + row["tier"]
                    matched[row["id"]] = (how, row["matched"])
                    scores.setdefault(row["id"], 0.0)
            for heading_id, old_wording in self._replacements(key).items():
                if heading_id not in tier:
                    tier[heading_id] = 3 * step + 2
                    matched[heading_id] = ("replaced", old_wording)
                    scores.setdefault(heading_id, 0.0)

        rows: list[tuple[int, sqlite3.Row]] = []
        for heading_id in scores:
            row = self._db.execute(
                "SELECT uri, vocabulary, category, label, usage_wc FROM headings WHERE id = ?",
                (heading_id,),
            ).fetchone()
            if (categories is None or row["category"] in categories) and (
                vocabularies is None or row["vocabulary"] in vocabularies
            ):
                rows.append((heading_id, row))
        every_word = self._with_every_word(phrase, {heading_id for heading_id, _ in rows})
        rows.sort(
            key=lambda pair: (
                shortlist_order(pair[1]["vocabulary"], pair[1]["category"]),
                tier.get(pair[0], _NO_TIER),
                pair[0] not in every_word,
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
                    taken[group],
                )
            )
        return results

    def _is_common(self, word: str) -> bool:
        """Whether a word is in more than _COMMON_WORD headings. Counting stops just past
        the line, so a very common word costs no more than a borderline one."""
        key = word.casefold()
        if key not in self._word_counts:
            if len(self._word_counts) >= _COUNTS_REMEMBERED:
                self._word_counts.clear()
            row = self._db.execute(_COUNT_UP_TO, (f'"{word}"', _COMMON_WORD + 1)).fetchone()
            self._word_counts[key] = row[0]
        return self._word_counts[key] > _COMMON_WORD

    def _list_small_shortlists(self) -> None:
        """List the headings and alternate forms in small shortlists in two temporary
        tables, which live in memory and go when the database is closed. Done once per
        opening; it takes a fraction of a second. Only the vocabularies and categories
        search knows the order of are checked; any other counts as big."""
        if self._small_listed:
            return
        self._db.executescript(_SMALL_LISTS)
        for vocabulary in VOCABULARY_ORDER:
            for category in CATEGORY_ORDER:
                group = (vocabulary, category)
                size = self._db.execute(_LIST_SIZE_UP_TO, (*group, _SMALL_SHORTLIST)).fetchone()
                if size[0] < _SMALL_SHORTLIST:
                    self._db.execute(_LIST_HEADINGS, group)
                    self._db.execute(_LIST_VARIANTS, group)
        self._small_listed = True

    def _exact_runs(self, phrase: str) -> dict[str, list[int]]:
        """Headings whose exact wording, on the heading or an alternate form, is a run of
        words in the phrase, so search keeps them even when their only link is a common
        word: "Texas literature" still considers "Literature". Gives the ids to keep in
        each index. All of a heading's alternate forms are kept too, so it scores as it
        would without the rule."""
        runs = json.dumps(sorted(word_runs(phrase, _LONGEST_RUN)))
        headings = [row[0] for row in self._db.execute(_RUN_HEADINGS, {"runs": runs})]
        variants = self._db.execute(_THEIR_VARIANTS, (json.dumps(headings),))
        return {"label": headings, "variant": [row[0] for row in variants]}

    def _replacements(self, key: str) -> dict[int, str]:
        """Current headings that replaced a deleted heading with this exact wording,
        following a replacement that was itself replaced. Maps each to the old wording."""
        found: dict[int, str] = {}
        for deleted in self._db.execute(_DELETED_EXACT, (key, key)).fetchall():
            seen = {deleted["id"]}
            step = [deleted["id"]]
            for _ in range(_MAX_REPLACEMENT_STEPS):
                later = []
                for heading_id in step:
                    for target in self._db.execute(_REPLACED_BY, (heading_id,)).fetchall():
                        if target["id"] in seen:
                            continue
                        seen.add(target["id"])
                        if target["status"] == "current" and target["form"] != "subdivision":
                            found.setdefault(target["id"], deleted["matched"])
                        elif target["status"] == "deleted":
                            later.append(target["id"])
                step = later
                if not step:
                    break
        return found

    def with_wording(
        self, wording: str, vocabulary: str, lc_forms: bool = False
    ) -> list[tuple[str, str]]:
        """Current headings in one vocabulary worded exactly like this, letter case and
        punctuation aside, as (uri, how) pairs.

        "label" means the heading's own wording. With lc_forms, a place also matches by how
        LC writes it ("lc_form"); FAST words places its own way. A deleted heading with
        this wording leads to what replaced it ("replaced"). This is how a heading in a
        record is found in the vocabulary; search is for phrases.
        """
        key = label_key(wording)
        rows = self._db.execute(_WORDED, (vocabulary, key)).fetchall()
        if rows:
            return [(row["uri"], "label") for row in rows]
        if lc_forms:
            rows = self._db.execute(_LC_FORM, (vocabulary, key)).fetchall()
            if rows:
                return [(row["uri"], "lc_form") for row in rows]
        found = []
        for heading_id in self._replacements(key):
            row = self._db.execute(
                "SELECT uri, vocabulary FROM headings WHERE id = ?", (heading_id,)
            ).fetchone()
            if row["vocabulary"] == vocabulary:
                found.append((row["uri"], "replaced"))
        return found

    def _with_every_word(self, phrase: str, heading_ids: set[int]) -> set[int]:
        """Which of these headings have every word of the phrase, on the heading or an
        alternate form. With one word, they all do."""
        if len(search_words(phrase)) < 2:
            return heading_ids
        query = fts_query(phrase, every_word=True)
        found = {row[0] for row in self._db.execute(_EVERY_WORD_LABEL, (query,))}
        found.update(row[0] for row in self._db.execute(_EVERY_WORD_VARIANT, (query,)))
        return found & heading_ids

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
    parser.add_argument(
        "--vocabulary",
        action="append",
        choices=VOCABULARY_ORDER,
        help="search only this vocabulary (repeat for more than one)",
    )
    parser.add_argument(
        "--meaning", action="store_true", help="add meaning-based search (ADR 0008)"
    )
    args = parser.parse_args(argv)

    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles default to an older encoding
    vocab = VocabDatabase(args.database, meaning=args.meaning)
    try:
        wanted = set(args.vocabulary) if args.vocabulary else None
        shortlist = None
        for hit in vocab.search(args.phrase, args.per_category, vocabularies=wanted):
            if (hit.vocabulary, hit.category) != shortlist:
                shortlist = (hit.vocabulary, hit.category)
                print(f"{hit.vocabulary.upper()} {hit.category}")
            if hit.matched_on == "replaced":
                via = f'  (replaces "{hit.matched_text}")'
            elif hit.matched_text != hit.label:
                via = f'  (via "{hit.matched_text}")'
            else:
                via = ""
            print(f"  {hit.rank}. {hit.matched_on:7} {hit.label}{via}  {hit.uri}")
        print()
        for notice in vocab.notices():
            print(notice)
    finally:
        vocab.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
