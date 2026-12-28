# Changelog

All notable changes are recorded here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Changed
- README and NOTICE use OCLC's preferred credit for the FAST data, link to its FAST page, and say that MetaBlue is independent of OCLC and the Library of Congress.

### Added
- ADR 0011: generated descriptions stay out of search. On a fair sample of 56,455 headings, written for $0.86, they didn't raise LC's headings in the top 5 (60% to 59% with word search, 67% either way with meaning search), so the rest aren't written for now (VOC #10).
- `descriptions/describe.py` writes heading descriptions through OpenRouter's batch service, and `experiments/description_search.py` measures whether they help search (ADR 0010, VOC #10). Neither is part of the installed package.
- ADR 0010: descriptions will be written by a script in this repository, outside the installed package, through OpenRouter's batch service, with several headings per request. Nothing new is installed, and the estimated full run is about $8–15 (VOC #9).
- ADR 0009: a tool should search in two rounds, showing its model the first round's results. On the 200-book recall test this raised LC's headings in the top 5 from 60% to 70% (76% with meaning search), at under a tenth of a cent per book (VOC #28).
- `python -m metablue_vocab.results` writes each test phrase's top results in the lists the recall check scores (LCSH topics and places, LCGFT, FAST places), with each heading's scope note, so a tool can show them to its model before it searches again (VOC #40, for VOC #28).
- The recall check's `--sources` option scores only the named groups of phrases, and pools just them, so a second round can be scored with the first-round phrases but apart from other second rounds (VOC #40).

## [0.2.0] - 2026-12-12

Adds meaning-based search as an optional add-on. Nothing changes for tools that don't turn it on, and the package itself still needs nothing beyond Python.

### Added
- Meaning-based search, as an optional add-on (ADR 0008, VOC #36):
  - Install `metablue-vocabulary[meaning]` (numpy and tokenizers), prepare a snapshot with `python -m metablue_vocab.meaning DATABASE`, and open it with `VocabDatabase(path, meaning=True)`.
  - In the LCSH topic and place lists, the LCGFT list and the FAST place list, search then also finds headings close in meaning to the phrase, marked `matched_on` "meaning". Exact and main-heading matches stay first.
  - `notices()` adds the model's license notice.
  - `search`, `measure` and `recall` take `--meaning`.
  - Without the add-on, nothing changes.
- `experiments/meaning_search.py` tests meaning-based search against word search on the recall check. It needs the separate `experiments` dependency group (numpy, sentence-transformers, model2vec, ONNX Runtime); the package itself still has no dependencies (VOC #12).
- The meaning-search experiment can also run bge-small with ONNX Runtime, test compact storage and headings' own wordings only, and time building the numbers (VOC #34). ADR 0008 decides to offer meaning search as an optional add-on with the light model.
- The LC Classification outline (6,571 class ranges, converted from LC's published PDFs) is included in the `lcc` folder, and the build uses it unless told otherwise, so nobody has to convert it themselves.
- The recall check gives partial credit. Next to the strict score (LC's own heading in the top 5, 10 or 20), it reports a second score that also counts a heading one step broader or narrower than LC's, by the links LCSH, LCGFT or FAST records, with examples. When only the main heading of LC's pre-combined heading turns up, that's counted on its own line, in neither score. No model judges anything, and the report says near misses are a guide until catalogers have weighed in (VOC #30).

## [0.1.0] - 2026-12-06

The first version for other tools to depend on. The README documents what a tool calls and what comes back.

### Added
- The package interface: `VocabDatabase`, `Candidate`, `SCHEMA_VERSION`, `VOCABULARY_ORDER`, `CATEGORY_ORDER` and `__version__` can be imported from `metablue_vocab`. Anything else is internal.
- `VocabDatabase` works in a `with` block, which closes it.
- The package ships its type information (`py.typed`), so tools that check types can check their calls to it.
- Moved from the MetaBlue Cataloging Assistant into its own repository (ADR 0003), as the `metablue_vocab` package with no runtime dependencies.
- FAST (all nine facets) and the LC Classification outline in one SQLite file per dated snapshot, with word search over headings and their "used for" forms. Deleted FAST headings are kept with what replaced them, and are never suggested.
- LCSH (with its subdivision records) and LCGFT, read from LC's bulk files at id.loc.gov (ADR 0004). Each heading keeps its notes, alternate and earlier forms, broader and related terms, class numbers, geographic area code and pattern group. Pre-combined headings list their parts in order. Deleted headings point to their replacements, including ones in LCGFT. Subdivision records can be looked up but are never suggested as headings. LC's generated place forms ("Oregon--Trail Creek Watershed (Jackson County)") find their place.
- FAST headings now find the LCSH headings they come from in the same database.
- Searching the exact wording of a deleted heading returns what replaced it, marked "replaced", following replacements that were themselves replaced. The command line shows which old heading a result replaces.
- Search returns a shortlist for each vocabulary and category, in a fixed order (LCSH, LCGFT, FAST), with each result's rank in its shortlist (ADR 0005). Headings with every word of the phrase come before partial matches, and a `vocabularies` filter limits search to the vocabularies a library uses.
- `python -m metablue_vocab.recall` measures shortlist recall: whether LC's own headings for real books come near the top of their shortlist when searching with phrases about each book. LC's headings are matched to the longest established heading they start with; LC's place names are found in FAST when LCSH doesn't have them. The first baseline, on the Cataloging Assistant's 200 test books, is 52% in the top 5.
- `VocabDatabase.with_wording` finds current headings worded exactly like a heading in a record, places by the form LC writes them in, and deleted headings' replacements.
- `python -m metablue_vocab.measure` checks a snapshot against the spec's own-label and search-time targets, and saves the results with the snapshot date. It also times 40 fixed topic phrases, on the first search after opening the database and again.

### Changed
- A phrase written as LC builds headings, a main heading and subdivisions joined by double dashes ("Ghosts -- Minnesota"), matches with or without spaces around the dashes, and its main heading ("Ghosts") comes right after exact matches, ahead of headings that only share its words (ADR 0007). Results found this way are marked "main". Shortlist recall on the Cataloging Assistant's 200 test books rose from 52% to 60% in the top 5.
- Search is faster on phrases with very common words like "United States", "New" or "literature" (ADR 0006). In topic, place and name shortlists, it skips headings whose only link to the phrase is one such word, unless the heading's exact wording is part of the phrase. Small shortlists, such as LCGFT and FAST genre terms, are never narrowed.
- The database layout is now version 4: a new index finds the headings in one vocabulary and category. Snapshots built with an earlier layout need rebuilding.

### Fixed
- The build no longer risks matching LC's broader and related terms the slow way, which made it run for hours with the new index.
- Spec, plan, status and tech stack documents, and the MetaBlue handbook's checks on every commit and in CI.
