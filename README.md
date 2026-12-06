# MetaBlue Vocabulary

> **Pre-alpha: in active development, not ready for use.** See [what works today](docs/STATUS.md).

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
