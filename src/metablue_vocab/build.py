"""Build a vocabulary database from source files already on disk.

    python -m metablue_vocab.build --fast-dir DIR --lc-dir DIR --lcc-outline FILE

The build never downloads anything. It writes to a temporary file and renames it
at the end, so a failed build never leaves a half-filled database behind.
"""

import argparse
import hashlib
import re
import sqlite3
import sys
import time
import zipfile
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import IO

from metablue_vocab import fast, lcsh
from metablue_vocab.lcc import Outline, parse_outline
from metablue_vocab.marc import iter_records
from metablue_vocab.model import Heading
from metablue_vocab.schema import INDEXES, SCHEMA_VERSION, TABLES
from metablue_vocab.text import label_key, nfc

LCC_URL = "https://www.loc.gov/aba/cataloging/classification/lcco/"
LCC_NOTICE = "Library of Congress Classification Outline. Public domain in the United States."
# The outline converted from LC's PDFs, kept in this project so nobody has to convert it.
SHIPPED_OUTLINE = Path(__file__).resolve().parents[2] / "lcc" / "lcc-outline.txt"
# OCLC's October 2024 release gives 19 identifiers to two headings each. Many more
# than that would mean something is wrong with the files, so the build stops.
MAX_ID_CONFLICTS = 100


class BuildError(RuntimeError):
    pass


@dataclass(frozen=True)
class SourceFile:
    """A FAST facet file, either on its own or inside OCLC's zip."""

    path: Path
    name: str  # for example FASTTopical.marcxml
    zipped: bool

    @contextmanager
    def open(self) -> Iterator[IO[bytes]]:
        if not self.zipped:
            with self.path.open("rb") as stream:
                yield stream
            return
        with zipfile.ZipFile(self.path) as archive, archive.open(self.name) as member:
            yield member

    def file_date(self) -> str | None:
        """OCLC's own date for the data, taken from inside the zip."""
        if not self.zipped:
            return None
        with zipfile.ZipFile(self.path) as archive:
            year, month, day, *_ = archive.getinfo(self.name).date_time
        return date(year, month, day).isoformat()


def find_fast_files(directory: Path) -> dict[str, SourceFile]:
    """Find FAST facet files anywhere under a folder, by the names OCLC gives them."""
    found: dict[str, SourceFile] = {}

    def add(source: SourceFile) -> None:
        if source.name in found:
            raise BuildError(
                f"two copies of {source.name}: {found[source.name].path} and {source.path}. "
                "Point --fast-dir at a folder with one release."
            )
        found[source.name] = source

    for path in sorted(directory.rglob("*")):
        if path.name in fast.FACET_FILES and path.is_file():
            add(SourceFile(path, path.name, zipped=False))
        elif path.suffix == ".zip" and zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as archive:
                members = [n for n in archive.namelist() if n in fast.FACET_FILES]
            for member in members:
                add(SourceFile(path, member, zipped=True))
    return found


def find_lc_files(directory: Path) -> dict[str, Path]:
    """Find LC's LCSH and LCGFT files under a folder, compressed or not, by vocabulary."""
    found: dict[str, Path] = {}
    for path in sorted(directory.rglob("*")):
        vocabulary = lcsh.FILES.get(path.name.removesuffix(".gz"))
        if vocabulary is None or not path.is_file():
            continue
        if vocabulary in found:
            raise BuildError(
                f"two copies of {path.name}: {found[vocabulary]} and {path}. "
                "Point --lc-dir at a folder with one download."
            )
        found[vocabulary] = path
    return found


def _download_date(path: Path) -> str | None:
    """LC downloads are kept in a folder named for the day they were made (ADR 0004)."""
    name = path.parent.name
    try:
        return date.fromisoformat(name).isoformat()
    except ValueError:
        return None


def _bare_name(name: str) -> str:
    """A place name without its closing qualifier: "Santa Cruz (Calif.)" -> "santa cruz"."""
    return label_key(re.sub(r"\s*\([^()]*\)\s*$", "", name))


def _alternate_forms(heading: Heading) -> list[tuple[str, str]]:
    """Every other wording a heading can be searched by, as (text, kind).

    Catalogers type places the LC way ("Santa Cruz (Calif.)"), which FAST only
    gives on its link to LC ("California--Santa Cruz" is FAST's own form). A place
    gets LC's form only when it has a single such link and both name the same thing
    once qualifiers are removed. FAST also links "Santa Cruz Region" to the city's
    LC name, and that must not make the region look like the city.
    """
    forms = [(text, "used_for") for text in heading.variants]
    forms += [(text, "earlier_form") for text in heading.earlier_forms]
    if heading.category == "geographic":
        places = [link for link in heading.lc_links if link.marc_tag == "751"]
        if len(places) == 1:
            form = places[0].label
            same_place = _bare_name(form) == _bare_name(heading.label.split("--")[-1])
            taken = {label_key(heading.label), *(label_key(text) for text in heading.variants)}
            if same_place and label_key(form) not in taken:
                forms.append((form, "lc_form"))
    return forms


def _sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


class _Writer:
    def __init__(self, db: sqlite3.Connection, outline: Outline) -> None:
        self.db = db
        self.outline = outline
        self.conflicts = 0

    def add_source(
        self,
        vocabulary: str,
        name: str,
        url: str,
        path: Path,
        notice: str,
        when: str | None,
        downloaded: str | None = None,
    ) -> int:
        cursor = self.db.execute(
            "INSERT INTO sources (vocabulary, file_name, url, file_date, downloaded, sha256, "
            "license_notice) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (vocabulary, name, url, when, downloaded, _sha256(path), notice),
        )
        if cursor.lastrowid is None:
            raise BuildError(f"could not record source {name}")
        return cursor.lastrowid

    def _add_conflict(self, heading: Heading, source_id: int) -> None:
        self.conflicts += 1
        if self.conflicts > MAX_ID_CONFLICTS:
            raise BuildError(
                f"more than {MAX_ID_CONFLICTS} identifiers are used twice "
                f"(latest: {heading.uri}, {heading.label!r}). Check the source files."
            )
        self.db.execute("UPDATE headings SET status = 'conflict' WHERE uri = ?", (heading.uri,))
        self.db.execute(
            "INSERT INTO id_conflicts VALUES (?, ?, ?, ?)",
            (heading.uri, heading.category, heading.label, source_id),
        )

    def add_heading(self, heading: Heading, source_id: int) -> None:
        cursor = self.db.execute(
            "INSERT INTO headings (uri, local_id, vocabulary, category, marc_tag, "
            "label, label_key, status, form, usage_lc, usage_wc, coordinates, source_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            # Only a repeated identifier is skipped; any other failure is an error.
            "ON CONFLICT(uri) DO NOTHING",
            (
                heading.uri,
                heading.local_id,
                heading.vocabulary,
                heading.category,
                heading.marc_tag,
                heading.label,
                label_key(heading.label),
                heading.status,
                heading.form,
                heading.usage_lc,
                heading.usage_wc,
                heading.coordinates,
                source_id,
            ),
        )
        if cursor.rowcount == 0:
            self._add_conflict(heading, source_id)
            return
        key = cursor.lastrowid
        self.db.executemany(
            "INSERT INTO variants (heading_id, label, label_key, kind) VALUES (?, ?, ?, ?)",
            [(key, text, label_key(text), kind) for text, kind in _alternate_forms(heading)],
        )
        self.db.executemany(
            "INSERT INTO relations (heading_id, kind, target_uri, target_label, position) "
            "VALUES (?, ?, ?, ?, ?)",
            [(key, r.kind, r.target_uri, r.target_label, r.position) for r in heading.relations],
        )
        self.db.executemany(
            "INSERT INTO codes VALUES (?, ?, ?)",
            [(key, scheme, code) for scheme, code in heading.codes],
        )
        self.db.executemany(
            "INSERT INTO lc_links VALUES (?, ?, ?, ?, ?, ?)",
            [(key, k.vocabulary, k.lc_id, k.uri, k.label, k.marc_tag) for k in heading.lc_links],
        )
        self.db.executemany(
            "INSERT INTO external_links VALUES (?, ?, ?, ?, ?)",
            [(key, e.source, e.url, e.label, e.relation) for e in heading.external_links],
        )
        self.db.executemany(
            "INSERT INTO notes VALUES (?, ?, ?)",
            [(key, tag, text) for tag, text in heading.notes],
        )
        numbers = []
        for number in heading.class_numbers:
            home = self.outline.locate(number.start, number.end)
            numbers.append(
                (key, number.start, number.end, number.caption, home.code if home else None)
            )
        self.db.executemany("INSERT INTO class_numbers VALUES (?, ?, ?, ?, ?)", numbers)

    def add_generated_forms(self, forms: list[lcsh.GeneratedForm]) -> int:
        """Store LC's generated subdivision forms of places on their place headings.

        Returns how many had no place heading to go with, which are left out.
        """
        rows = []
        for form in forms:
            place = self.db.execute(
                "SELECT id FROM headings WHERE uri = ?", (form.place_uri,)
            ).fetchone()
            if place is not None:
                rows.append(
                    (
                        place[0],
                        form.label,
                        label_key(form.label),
                        "geographic_subdivision",
                        form.uri,
                    )
                )
        self.db.executemany(
            "INSERT INTO variants (heading_id, label, label_key, kind, uri) VALUES (?, ?, ?, ?, ?)",
            rows,
        )
        return len(forms) - len(rows)

    def add_outline(self, source_id: int) -> None:
        rows = []
        for item in self.outline.ranges:
            parent = self.outline.parent(item)
            rows.append(
                (
                    item.code,
                    item.caption,
                    item.letters,
                    item.letters_end,
                    item.start,
                    item.end,
                    parent.code if parent else None,
                    " > ".join(self.outline.path(item)),
                    source_id,
                )
            )
        self.db.executemany("INSERT INTO lcc_ranges VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
        self.db.execute("UPDATE sources SET record_count = ? WHERE id = ?", (len(rows), source_id))


# Matches a term LC gives only by its wording. The + keeps SQLite from looking it up by
# vocabulary, which reads every LCSH heading for each term; before ANALYZE it can't tell
# the wording index is far better.
LINK_BY_WORDING = """
UPDATE relations SET target_id = (
    SELECT min(t.id) FROM headings t JOIN headings s ON s.id = relations.heading_id
    WHERE t.label_key = label_key(relations.target_label)
    AND +t.vocabulary = s.vocabulary AND t.status = 'current'
    HAVING count(*) = 1
) WHERE target_uri IS NULL AND target_label != ''
"""


def _link_relations(db: sqlite3.Connection) -> None:
    """Point each broader, related or replacement term at the heading it names.

    FAST gives an identifier for each one. LC's own records often give only the
    wording, so a term without an identifier is matched by its exact wording in the
    same vocabulary, and only when exactly one current heading has that wording.
    """
    db.execute(
        "UPDATE relations SET target_id = "
        "(SELECT t.id FROM headings t WHERE t.uri = relations.target_uri) "
        "WHERE target_uri IS NOT NULL"
    )
    db.create_function("label_key", 1, label_key, deterministic=True)
    db.execute(LINK_BY_WORDING)


def _add_reverse_related_links(db: sqlite3.Connection) -> int:
    """LC's related terms go both ways, but a record doesn't always list the other side.

    Adds the missing side for LCSH and LCGFT, and returns how many were added.
    """
    cursor = db.execute(
        "INSERT INTO relations (heading_id, kind, target_uri, target_label, target_id) "
        "SELECT r.target_id, 'related', s.uri, s.label, s.id "
        "FROM relations r JOIN headings s ON s.id = r.heading_id "
        "WHERE r.kind = 'related' AND r.target_id IS NOT NULL "
        "AND s.vocabulary IN ('lcsh', 'lcgft') "
        "AND NOT EXISTS (SELECT 1 FROM relations x WHERE x.heading_id = r.target_id "
        "AND x.kind = 'related' AND x.target_id = r.heading_id)"
    )
    return cursor.rowcount


def _unmatched_narrower(db: sqlite3.Connection, narrower: list[tuple[str, str]]) -> int:
    """How many of LC's own narrower links have no broader link the other way.

    Narrower terms are worked out by reading broader links backwards (ADR 0004).
    LC lists narrower terms on some records only, so they are a check, not a source.
    """
    db.execute("CREATE TEMP TABLE lc_narrower (parent TEXT NOT NULL, child TEXT NOT NULL)")
    db.executemany("INSERT INTO lc_narrower VALUES (?, ?)", narrower)
    row = db.execute(
        "SELECT count(*) FROM lc_narrower n WHERE NOT EXISTS ("
        " SELECT 1 FROM headings c JOIN relations r ON r.heading_id = c.id"
        " JOIN headings p ON p.id = r.target_id"
        " WHERE c.uri = n.child AND p.uri = n.parent AND r.kind = 'broader')"
    ).fetchone()
    db.execute("DROP TABLE lc_narrower")
    return int(row[0])


def _index_for_search(db: sqlite3.Connection) -> None:
    """Fill the word-search indexes.

    Only current headings can be searched, and LC's subdivision records are left out
    because they are never suggested on their own (ADR 0004).
    """
    db.create_function("nfc", 1, nfc, deterministic=True)
    db.execute(
        "INSERT INTO heading_fts (rowid, label) "
        "SELECT id, nfc(label) FROM headings WHERE status = 'current' AND form != 'subdivision'"
    )
    db.execute(
        "INSERT INTO variant_fts (rowid, label) "
        "SELECT v.id, nfc(v.label) FROM variants v "
        "JOIN headings h ON h.id = v.heading_id "
        "WHERE h.status = 'current' AND h.form != 'subdivision'"
    )
    db.execute("INSERT INTO heading_fts (heading_fts) VALUES ('optimize')")
    db.execute("INSERT INTO variant_fts (variant_fts) VALUES ('optimize')")


def build(
    fast_files: dict[str, SourceFile],
    lcc_outline: Path,
    destination: Path,
    snapshot: str,
    log: IO[str] | None = None,
    replace: bool = False,
    lc_files: dict[str, Path] | None = None,
) -> Path:
    """Build the database at `destination`.

    An existing snapshot is never replaced unless asked, because test results and
    records point to a snapshot by its date and expect it not to change.
    """
    log = log or sys.stderr
    if destination.exists() and not replace:
        raise BuildError(
            f"{destination} already exists. Snapshots shouldn't change once made; "
            "use a new snapshot date, or --replace to rebuild this one."
        )
    outline = Outline(parse_outline(lcc_outline.read_text(encoding="utf-8").splitlines()))
    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_suffix(".partial")
    partial.unlink(missing_ok=True)

    db = sqlite3.connect(partial)
    try:
        # Safe because a failed build is thrown away whole.
        db.execute("PRAGMA journal_mode = OFF")
        db.execute("PRAGMA synchronous = OFF")
        db.executescript(TABLES)
        writer = _Writer(db, outline)
        lcc_source = writer.add_source(
            "lcc", lcc_outline.name, LCC_URL, lcc_outline, LCC_NOTICE, None
        )
        writer.add_outline(lcc_source)

        for name, source in sorted(fast_files.items()):
            category, tag = fast.FACET_FILES[name]
            started = time.monotonic()
            source_id = writer.add_source(
                "fast",
                name,
                fast.source_url(name),
                source.path,
                fast.FAST_NOTICE,
                source.file_date(),
            )
            added = skipped = 0
            with source.open() as stream:
                for record in iter_records(stream):
                    heading = fast.parse_heading(record, category, tag)
                    if heading is None:
                        skipped += 1
                        continue
                    writer.add_heading(heading, source_id)
                    added += 1
            db.execute(
                "UPDATE sources SET record_count = ?, skipped_count = ? WHERE id = ?",
                (added, skipped, source_id),
            )
            db.commit()
            seconds = time.monotonic() - started
            print(
                f"{name}: {added:,} headings, {skipped:,} skipped, {seconds:.0f}s",
                file=log,
                flush=True,
            )

        forms: list[lcsh.GeneratedForm] = []
        narrower: list[tuple[str, str]] = []
        for vocabulary, path in sorted((lc_files or {}).items()):
            started = time.monotonic()
            source_id = writer.add_source(
                vocabulary,
                path.name,
                lcsh.download_url(path.name),
                path,
                lcsh.LC_NOTICE,
                None,
                _download_date(path),
            )
            kinds: Counter[str] = Counter()
            newest = ""
            for line in lcsh.iter_lines(path):
                parsed = lcsh.parse_line(line, vocabulary)
                kinds[parsed.kind] += 1
                newest = max(newest, parsed.changed or "")
                if parsed.heading is not None:
                    writer.add_heading(parsed.heading, source_id)
                    narrower.extend((parsed.heading.uri, child) for child in parsed.narrower)
                if parsed.generated_form is not None:
                    forms.append(parsed.generated_form)
            skipped = kinds["skipped"]
            db.execute(
                "UPDATE sources SET record_count = ?, skipped_count = ?, file_date = ? "
                "WHERE id = ?",
                (sum(kinds.values()) - skipped, skipped, newest or None, source_id),
            )
            db.commit()
            seconds = time.monotonic() - started
            counts = ", ".join(f"{n:,} {kind}" for kind, n in sorted(kinds.items()))
            print(f"{path.name}: {counts}, {seconds:.0f}s", file=log, flush=True)

        if writer.conflicts:
            print(f"{writer.conflicts} identifiers used twice; never suggested", file=log)
        if forms:
            orphans = writer.add_generated_forms(forms)
            print(
                f"{len(forms) - orphans:,} generated place forms stored, "
                f"{orphans:,} with no place heading left out",
                file=log,
            )
        print("indexing...", file=log, flush=True)
        db.executescript(INDEXES)
        _link_relations(db)
        if lc_files:
            added = _add_reverse_related_links(db)
            print(f"{added:,} related links added for the other side", file=log)
            unmatched = _unmatched_narrower(db, narrower)
            print(
                f"LC's own narrower links: {len(narrower):,}, "
                f"{unmatched:,} with no broader link the other way",
                file=log,
            )
        _index_for_search(db)
        db.executemany(
            "INSERT INTO snapshot VALUES (?, ?)",
            [("snapshot_date", snapshot), ("schema_version", str(SCHEMA_VERSION))],
        )
        db.commit()
        db.execute("ANALYZE")
        db.commit()
    except BaseException:
        db.close()
        partial.unlink(missing_ok=True)
        raise
    db.close()
    partial.replace(destination)
    return destination


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the local vocabulary database.")
    parser.add_argument("--fast-dir", type=Path, required=True, help="folder with FAST zips")
    parser.add_argument(
        "--lc-dir", type=Path, required=True, help="folder with LC's LCSH and LCGFT downloads"
    )
    parser.add_argument(
        "--lcc-outline",
        type=Path,
        default=SHIPPED_OUTLINE,
        help="LCC outline text file (default: the one in this project's lcc folder)",
    )
    parser.add_argument("--out", type=Path, default=Path("data/vocab"))
    parser.add_argument("--snapshot", default=date.today().isoformat())
    parser.add_argument(
        "--allow-partial", action="store_true", help="build even if some source files are missing"
    )
    parser.add_argument(
        "--replace", action="store_true", help="rebuild a snapshot that already exists"
    )
    args = parser.parse_args(argv)

    files = find_fast_files(args.fast_dir)
    lc_files = find_lc_files(args.lc_dir)
    missing = sorted(set(fast.FACET_FILES) - set(files))
    missing += sorted(f"{name}.gz" for name, v in lcsh.FILES.items() if v not in lc_files)
    if missing and not args.allow_partial:
        parser.error(f"missing source files: {', '.join(missing)}")
    destination = args.out / args.snapshot / "vocab.sqlite"
    try:
        path = build(
            files,
            args.lcc_outline,
            destination,
            args.snapshot,
            replace=args.replace,
            lc_files=lc_files,
        )
    except BuildError as error:
        parser.error(str(error))
    print(f"built {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
