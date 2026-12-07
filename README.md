# MetaBlue Vocabulary

> **Alpha: version 0.1.0 is ready for MetaBlue tools to build on; expect changes before 1.0.** See [what works today](docs/STATUS.md).

A local, searchable copy of the vocabularies catalogers choose headings from: FAST, the Library of Congress Subject Headings (LCSH), LC Genre/Form Terms (LCGFT) and the LC Classification outline. Each heading keeps its real identifier, its notes, and its broader, narrower and related terms, so software (and the AI models inside it) can only suggest headings that actually exist.

It's part of [MetaBlue](https://github.com/metablue-org): free, open-source tools for library technical services. The MetaBlue Cataloging Assistant uses it to suggest subject headings, and other MetaBlue tools can too.

## Why a local copy

- **Real headings only.** Every identifier a tool suggests is read from this database, so it can't be made up.
- **Context, not just labels.** Notes and related terms help people and models tell similar headings apart.
- **Fast and polite.** Thousands of lookups a day stay on your machine instead of going to id.loc.gov.

## What works today

LCSH (with its subdivision records), LCGFT, FAST (all nine facets) and the LC Classification outline, in one SQLite file per dated snapshot, with word search that returns a shortlist for each vocabulary and category. See [STATUS.md](docs/STATUS.md) and the [plan](docs/PLAN.md).

## Getting started

Requires [uv](https://docs.astral.sh/uv/) and Python 3.12+. It needs no other software: search uses SQLite's built-in full-text search.

The database builds from files you download yourself: OCLC's FAST MARCXML zips, LC's LCSH and LCGFT files (MADS/RDF as JSON-LD, from [id.loc.gov/download](https://id.loc.gov/download/), kept in a folder named for the download date), and the LC Classification outline as a text file with one range per line.

```
uv sync
uv run python -m metablue_vocab.build --fast-dir <folder with FAST zips> --lc-dir <folder with LC files> --lcc-outline <outline.txt>
uv run python -m metablue_vocab.search data/vocab/<date>/vocab.sqlite "urban planning"
uv run python -m metablue_vocab.search data/vocab/<date>/vocab.sqlite "urban planning" --vocabulary lcsh --vocabulary lcgft
uv run python -m metablue_vocab.measure data/vocab/<date>/vocab.sqlite
uv run python -m metablue_vocab.recall data/vocab/<date>/vocab.sqlite recall-input.jsonl
```

Each snapshot is kept as built. Add `--replace` to rebuild one that already exists. `measure` checks a snapshot against the spec's targets: it searches 300 headings in each vocabulary by their own labels and times those searches, times 40 fixed topic phrases on the first search after opening and again, then saves the results in a `measurements` folder next to the database. `recall` measures whether LC's own headings for real books turn up near the top of their shortlists, using the file the Cataloging Assistant writes from its test set (`python -m metablue_cataloging.eval.phrases export`), and saves its results there too. The design is in [ADR 0002](docs/adr/0002-local-vocabulary-database.md), and how LC's files are read is in [ADR 0004](docs/adr/0004-reading-lcsh-and-lcgft.md).

## Using it from another tool

The MetaBlue Cataloging Assistant, and any other Python tool, uses the package directly. Version 0.1.0 is the first one meant for that. Install it from its tag:

```
uv add "metablue-vocabulary @ git+https://github.com/metablue-org/vocabulary@v0.1.0"
```

The repository is private for now, so installing needs access to it.

### What a tool calls

```python
from pathlib import Path

from metablue_vocab import VocabDatabase

with VocabDatabase(Path("data/vocab/2026-12-03/vocab.sqlite")) as vocab:
    for found in vocab.search("Ghosts -- Minnesota", vocabularies={"lcsh", "lcgft"}):
        print(found.vocabulary, found.category, found.rank, found.label, found.uri)
    detail = vocab.heading("http://id.loc.gov/authorities/subjects/sh85054821")
    matches = vocab.with_wording("Land use--Planning", "lcsh")
    notices = vocab.notices()
```

| Call | What it does | What comes back |
|---|---|---|
| `VocabDatabase(path)` | Opens a snapshot, read-only. Use it in a `with` block, or call `close()`. | Raises `FileNotFoundError` if there's no file, and `ValueError` if the snapshot was built with a different layout (rebuild it). |
| `search(phrase, per_category=5, categories=None, vocabularies=None)` | Word search for a short topic phrase ([ADR 0005](docs/adr/0005-shortlists-per-vocabulary.md)). `categories` and `vocabularies` are sets that narrow it, such as `{"topical"}` or `{"lcsh", "lcgft"}`. | A list of `Candidate`: up to `per_category` results for each vocabulary and category, one shortlist after another (LCSH, then LCGFT, then FAST). |
| `heading(uri)` | Everything stored about one heading, current or not. This is also how a tool checks a link before using it. | A dict (below), or `None` if the URI isn't in the vocabulary. |
| `with_wording(wording, vocabulary, lc_forms=False)` | Finds a heading by its exact wording, as copied from a record, ignoring letter case and spacing. With `lc_forms`, a place also matches by how LC writes it. | A list of `(uri, how)` pairs. `how` is `"label"`, `"lc_form"` or `"replaced"` (the wording belongs to a deleted heading; the URI is what replaced it). |
| `notices()` | The license notices for the data in this snapshot. A tool that shows or shares FAST data must show them. | A list of strings. |
| `snapshot_date` | The snapshot's date. | A string such as `"2026-12-03"`. |

One `VocabDatabase` can be used for many searches; it remembers word counts while open. Open one per thread.

### A search result (`Candidate`)

| Field | Meaning |
|---|---|
| `uri` | The heading's identifier: id.loc.gov for LCSH and LCGFT, id.worldcat.org for FAST. |
| `vocabulary` | `"lcsh"`, `"lcgft"` or `"fast"`. |
| `category` | Which shortlist it's in: `"topical"`, `"geographic"`, `"genre_form"`, `"chronological"`, `"event"`, `"personal"`, `"corporate"`, `"meeting"` or `"title"`. |
| `label` | The heading as the vocabulary writes it, such as `"Land use--Planning"`. |
| `rank` | Its place in its own shortlist, from 1. Ranks aren't comparable across shortlists. |
| `matched_on` | Why it was suggested: `"exact"` (the phrase is its wording or an alternate form), `"main"` (the phrase's main heading, [ADR 0007](docs/adr/0007-main-heading-of-a-phrase.md)), `"replaced"` (the phrase is a deleted heading's wording), `"label"` or `"variant"` (words matched its label or an alternate form). |
| `matched_text` | The wording that matched, for showing a cataloger why. |
| `score` | The word-match score used to order results inside a shortlist. Not meaningful on its own. |
| `usage_wc` | How many WorldCat records use the heading. FAST only; `None` for LCSH and LCGFT. |

Search never suggests deleted headings, subdivision records or headings whose identifier the source gave to two different headings.

### A heading's details (`heading(uri)`)

| Key | Meaning |
|---|---|
| `uri`, `local_id`, `vocabulary`, `category`, `label`, `marc_tag` | Who the heading is. `marc_tag` is the authority record's heading field (150, 151, 155 and so on). |
| `status` | `"current"`, `"deleted"` or `"conflict"`. Only a current heading may be used in a record. |
| `form` | `"simple"`, `"precombined"` (a heading with subdivisions, whose parts are listed as `component` relations) or `"subdivision"` (only ever follows another heading). |
| `usage_wc`, `usage_lc`, `coordinates` | FAST's usage counts and a place's coordinates; `None` elsewhere. |
| `variants` | Other wordings: `label`, `kind` (`used_for`, `lc_form`, `earlier_form` or `geographic_subdivision`) and `uri`. |
| `relations` | `kind` (`broader`, `related`, `component`, `replaced_by`, `earlier` or `later`), `target_uri`, `target_label`, `target_status` (`None` if the target isn't in the vocabulary) and `position` (for components). |
| `narrower` | Current headings that list this one as broader: `uri` and `label`. |
| `notes` | `marc_tag` and `text` of LC's and OCLC's notes, such as scope notes. |
| `class_numbers` | `start`, `end`, `caption`, and where they fall in the LC Classification outline: `outline_code` and `outline_path`. |
| `lc_links` | For FAST headings, the LC heading they come from: `vocabulary`, `lc_id`, `uri`, `label`, `marc_tag`. |
| `external_links` | Links to other sources (Wikidata, VIAF, GeoNames and others): `source`, `url`, `label`, `relation`. |
| `codes` | LC's geographic area code (`gac`) and pattern group (`lc_pattern`). |
| `conflicts` | When `status` is `"conflict"`, the other heading the source gave the same identifier. |

Keys not listed here (`id`, `label_key`, `source_id`) are internal.

### What "stable" means

The calls, fields and keys above are the package's interface. It follows [Semantic Versioning](https://semver.org/): while the version starts with 0, a minor version (0.2.0) may change the interface, and the [changelog](CHANGELOG.md) says how. A patch version (0.1.1) never does. The database layout has its own number (`SCHEMA_VERSION`, now 4). A new layout means rebuilding snapshots, and it always comes with a new minor version. Everything else in the package, including the module layout and the command-line output, may change at any time.

## Development

For development:

```
uv run pre-commit install          # checks run on every commit
uv run pre-commit run --all-files  # run every check now
```

## How it's built

This project follows the [MetaBlue handbook](https://github.com/metablue-org/handbook).

- [Spec](docs/SPEC.md): what it's for and how we measure it
- [Plan](docs/PLAN.md): phases and how we know each is done
- [Status](docs/STATUS.md): what works today
- [Tech stack](docs/TECH_STACK.md)
- [Decision records](docs/adr/)
- [Changelog](CHANGELOG.md)

## Data licenses

FAST data is © OCLC, made available under the [ODC Attribution License](https://opendatacommons.org/licenses/by/1-0/). Anyone who shares a database built from it must include that notice. Library of Congress vocabularies are in the public domain in the United States. See [NOTICE](NOTICE).

## License

The code is under the [Apache License 2.0](LICENSE).
