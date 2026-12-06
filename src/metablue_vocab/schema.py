"""The database layout: one SQLite file per dated snapshot (ADR 0002)."""

# Bump when the layout changes, so search refuses to read a database it doesn't understand.
SCHEMA_VERSION = 4

TABLES = """
CREATE TABLE snapshot (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE sources (
    id INTEGER PRIMARY KEY,
    vocabulary TEXT NOT NULL,
    file_name TEXT NOT NULL,
    url TEXT NOT NULL,
    file_date TEXT,  -- the source's own date for its data
    downloaded TEXT,  -- when we downloaded it, if known
    sha256 TEXT NOT NULL,
    license_notice TEXT NOT NULL,
    record_count INTEGER NOT NULL DEFAULT 0,
    skipped_count INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE headings (
    id INTEGER PRIMARY KEY,
    uri TEXT NOT NULL UNIQUE,
    local_id TEXT NOT NULL,
    vocabulary TEXT NOT NULL,
    category TEXT NOT NULL,
    marc_tag TEXT NOT NULL,
    label TEXT NOT NULL,
    label_key TEXT NOT NULL,
    status TEXT NOT NULL,
    form TEXT NOT NULL DEFAULT 'simple',  -- simple, precombined or subdivision (ADR 0004)
    usage_lc INTEGER,
    usage_wc INTEGER,
    coordinates TEXT,
    source_id INTEGER NOT NULL REFERENCES sources(id)
);
-- Identifiers that a source gives to two different headings. A link made from one
-- could mean either, so the first is marked "conflict" in headings, the other is
-- listed here, and neither is ever suggested.
CREATE TABLE id_conflicts (
    uri TEXT NOT NULL,
    category TEXT NOT NULL,
    label TEXT NOT NULL,
    source_id INTEGER NOT NULL REFERENCES sources(id)
);
CREATE TABLE variants (
    id INTEGER PRIMARY KEY,
    heading_id INTEGER NOT NULL REFERENCES headings(id),
    label TEXT NOT NULL,
    label_key TEXT NOT NULL,
    -- used_for; lc_form (how LC writes a place name); earlier_form (a wording LC
    -- used before); or geographic_subdivision (LC's form of a place for use after
    -- a topic, which has its own LC identifier in uri)
    kind TEXT NOT NULL,
    uri TEXT
);
-- target_id is filled in at the end of the build: by identifier when the record
-- gives one, otherwise by exact wording (LC's records often give only the wording).
CREATE TABLE relations (
    heading_id INTEGER NOT NULL REFERENCES headings(id),
    kind TEXT NOT NULL,
    target_uri TEXT,
    target_label TEXT NOT NULL,
    target_id INTEGER REFERENCES headings(id),
    position INTEGER  -- a component's place in a pre-combined heading, from 1
);
CREATE TABLE lc_links (
    heading_id INTEGER NOT NULL REFERENCES headings(id),
    vocabulary TEXT NOT NULL,
    lc_id TEXT NOT NULL,
    uri TEXT NOT NULL,
    label TEXT NOT NULL,
    marc_tag TEXT NOT NULL
);
CREATE TABLE external_links (
    heading_id INTEGER NOT NULL REFERENCES headings(id),
    source TEXT NOT NULL,
    url TEXT NOT NULL,
    label TEXT NOT NULL,
    relation TEXT
);
CREATE TABLE notes (
    heading_id INTEGER NOT NULL REFERENCES headings(id),
    marc_tag TEXT NOT NULL,
    text TEXT NOT NULL
);
-- Codes a heading carries: gac (MARC geographic area codes, as in field 043) and
-- lc_pattern (the pattern group that governs which subdivisions it can take).
CREATE TABLE codes (
    heading_id INTEGER NOT NULL REFERENCES headings(id),
    scheme TEXT NOT NULL,
    code TEXT NOT NULL
);
CREATE TABLE lcc_ranges (
    code TEXT PRIMARY KEY,
    caption TEXT NOT NULL,
    letters TEXT NOT NULL,
    letters_end TEXT,
    start REAL,
    end REAL,
    parent_code TEXT,
    path TEXT NOT NULL,
    source_id INTEGER NOT NULL REFERENCES sources(id)
);
CREATE TABLE class_numbers (
    heading_id INTEGER NOT NULL REFERENCES headings(id),
    start TEXT NOT NULL,
    end TEXT,
    caption TEXT,
    outline_code TEXT REFERENCES lcc_ranges(code)
);
-- Word search. Headings and alternate forms get separate indexes: mixing them
-- pushes well-described headings down the results (measured in library-match).
CREATE VIRTUAL TABLE heading_fts USING fts5(
    label, content='', tokenize='porter unicode61 remove_diacritics 2'
);
CREATE VIRTUAL TABLE variant_fts USING fts5(
    label, content='', tokenize='porter unicode61 remove_diacritics 2'
);
"""

# Created after loading, which is much faster than keeping them current row by row.
INDEXES = """
CREATE INDEX headings_label_key ON headings(label_key);
-- Finds the headings in one shortlist, such as LCGFT genre terms (ADR 0006).
CREATE INDEX headings_list ON headings(vocabulary, category);
CREATE INDEX variants_label_key ON variants(label_key);
CREATE INDEX variants_heading ON variants(heading_id);
CREATE INDEX relations_heading ON relations(heading_id);
CREATE INDEX relations_target ON relations(target_id, kind);
CREATE INDEX lc_links_heading ON lc_links(heading_id);
CREATE INDEX lc_links_lc_id ON lc_links(lc_id);
CREATE INDEX external_links_heading ON external_links(heading_id);
CREATE INDEX notes_heading ON notes(heading_id);
CREATE INDEX codes_heading ON codes(heading_id);
CREATE INDEX class_numbers_heading ON class_numbers(heading_id);
CREATE INDEX class_numbers_outline ON class_numbers(outline_code);
"""
