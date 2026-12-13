# 2. A local vocabulary database for subjects, genre/form and classification

> **Moved from the Cataloging Assistant.** This record was written as ADR 0009 in `metablue-org/cataloging-assistant` on 2026-11-29 and is copied here unchanged apart from its number. "The workbench", "Harness 3", "the gatekeeper", "the PRD", `metablue_cataloging.llm` and `config/models.yaml` refer to that project, and "ADR 0002" and "ADR 0006" below are its records on the model gateway and zero data retention. [ADR 0003](0003-own-repository.md) explains the move and what changes because of it.

Date: 2026-11-29
Status: Accepted

## Context

Harness 3 and the workbench agent need to search subject vocabularies thousands of times a day, and every heading they suggest must be a real entry with a real identifier. The PRD's Phase 1 calls for a local copy of LCSH, FAST and the LCC outline, searchable by words and by meaning. Each heading carries its notes and related terms, plus a short description written by a model and labeled as generated.

What already exists, in Matt's earlier project `library-match`:

- **FAST:** all nine facets, about 2 million headings, built on 2026-08-31 from OCLC's October 2024 files. The original source files are still cached on disk, so nothing needs downloading again.
  - It keeps only the heading, its alternate forms and its matching LCSH label. It has no broader, narrower or related terms, and FAST records carry no scope notes at all.
  - Some of its LCSH labels are malformed (for example, "Literacy programs nnd").
- **The LCC outline:** about 6,600 class ranges, converted from LC's PDFs.
- **Word search:** DuckDB's full-text search over the FAST headings. About 200 ms per query.
- **Meaning-based search:** a local embedding model (bge-small) over the seven FAST facets that aren't names.

What library-match measured, which this design keeps:

- **A paragraph is not a query.** Searching with a book's summary found few of the cataloger's headings. Searching with short topic phrases that a model pulled out first did much better (about 12 points better at the same depth).
- **Alternate forms belong in their own index.** Mixing "used for" terms into the main heading text dropped exact-match finds from 96% to 66%.
- **Take the best few from each category.** Without that, a single top-N list is all topical headings and never reaches the place name.
- **Meaning-based search doesn't suit names.** The vector for "Smith, John" sits near "Smith, Jane", so names use word search only.
- **Combine result lists by rank, not by score.** Rank fusion needed no tuning.

LCSH and LCGFT were never built there. The README already promises LCGFT genre/form terms, so they belong here too.

## Decision

### What goes in

| Vocabulary | Phase 1 | Source | License |
|---|---|---|---|
| LCSH, including subdivision records | Yes | id.loc.gov bulk download | Public domain (US) |
| LCGFT | Yes | id.loc.gov bulk download | Public domain (US) |
| FAST, all nine facets | Yes | OCLC files already cached by library-match | ODC-By: attribution required |
| LCC outline | Yes | library-match's converted outline | Public domain (US) |
| LC Name Authority File | No: stays a live lookup on id.loc.gov, cached | | |
| MeSH, Homosaurus, LCDGT and others | Later, if catalogers ask (PRD open question) | | |

The name authority file is far bigger than the rest combined, and the authority linker only needs a handful of names per record. A live, cached lookup suits it better.

**Place names are the exception.** Geographic headings in a 651 field, such as "Santa Cruz (Calif.)", are name authority records, not LCSH. FAST's geographic records link to them by their LC name ID (n79083269 for Santa Cruz), so the FAST geographic facet gives a local list of places with their LC identifiers. It's the first lookup for a place, and the live name lookup is the fallback. FAST writes places its own way ("California--Santa Cruz"), so the build also makes LC's form from the link searchable, when both name the same place once qualifiers are removed. (FAST links "Santa Cruz Region" to the city's LC name too.) A 651 `$0` still comes only from a retrieved record, as with every other link.

### How it is stored

- One database file per dated snapshot, at `data/vocab/<snapshot-date>/vocab.sqlite`, built by a script from the source files. It is never committed, and the app opens it read-only. The build won't overwrite an existing snapshot unless asked, because test results point to a snapshot by its date and expect it not to change.
- **SQLite with its built-in full-text search (FTS5)**, which comes with Python, so word search needs no new dependency. Looking up one heading or checking a link takes a few milliseconds, many people can read the file at once, and it is a single file that is easy to copy to a server.
  - **Measured on the first build** (FAST and LCC, 1.5 GB, about 13 minutes on Matt's laptop): a typical search takes 0.1 to 0.2 seconds and about one in twenty takes a second or more. Long phrases made of common words, and searches before the file is cached, can take a few seconds, because every match has to be ranked within its category. That's fine for an agent or a person, but it needs another look before large batches.
  - **Alternative considered: DuckDB**, as in library-match. It's proven on these files, but it's a new dependency. An earlier draft said it would be slower per query. That wasn't measured: library-match saw about 160 to 200 ms per query, so its speed is comparable and may be better.
- **The build reads the original files directly** (MARCXML for FAST; the id.loc.gov bulk files for LCSH and LCGFT) instead of copying library-match's tables. That brings in the broader, narrower and related links library-match dropped, fixes the malformed LCSH labels, and records exactly where each row came from. library-match's code and measurements are the guide, not its output.

### What each heading holds

- **Identifier:** the id.loc.gov URI (or the FAST URI) is the key. A suggested `$0` is always read from this table, which is how the "no made-up links" rule is enforced.
- **Basic details:** vocabulary, category (topical, geographic, genre/form, and so on), MARC tag, the authorized label, and status (current, or deprecated with what replaced it).
  - **FAST's files include deleted headings,** marked in the record's leader, with their replacements in field 682. About 46,000 topical headings are like this. library-match's parser didn't check the mark, so its data treats them as valid. The build stores them as deleted and never suggests them.
  - **OCLC's October 2024 release also gives 19 identifiers to two unrelated headings each** (for example, one is both "Satirical operas" and an event in Ukraine). A link made from one could mean either, so both are recorded and neither is suggested. More than 100 such clashes stops the build.
- **Alternate forms** ("used for").
- **Links:**
  - broader and related terms, as the records give them. Each is linked to the heading it names: by identifier when the record gives one, as FAST always does, or by exact wording in the same vocabulary, since LC's own records often give only the wording. Each link also says whether that heading is current, so a deleted broader term can't pass for a live one.
  - narrower terms, which records don't list: the build works them out by reversing every broader link
  - FAST to its LCSH source heading, and FAST places to their LC name ID
  - LCSH and FAST to LCC class numbers where the record gives them
- **Outside links:** FAST's links to Wikidata, Wikipedia and the French and German national libraries' vocabularies, and for places, map coordinates, GeoNames and VIAF. They're kept as links only. No text is copied from those sites, and Wikipedia's text, which has a share-alike license, never goes into descriptions.
- **LC's own notes:** scope notes, and the history and example notes where they exist.
- **A generated description** (see below).
- **Snapshot details:** for each source, the file name, its URL, the date, a checksum and the license notice.

### How search works

1. **Word search over headings** (one FTS index), returning the best few in each category of each vocabulary, so FAST and LCSH don't compete for the same places.
2. **Word search over alternate forms**, kept as a separate index, as library-match measured.
3. **Meaning-based search**, added only when it beats word search on the eval.
   - It is a separate layer that can be rebuilt, keyed by the embedding model's name, and never covers personal or corporate names.
   - It needs new software (at least numpy, plus an embedding model). Matt approves that before it's added, and the build step compares a lighter option against the sentence-transformers setup library-match used.
4. **Results are combined by rank**, then shown to the agent or harness with each heading's notes, broader and related terms, and description, so the model chooses from real entries with context.

The search assumes it gets short topic phrases. Pulling those out of the item is the harness's or agent's job, not the database's.

### Class numbers

- **FAST's class number fields need tidying.** A few hundred hold place codes ("n-us-mi") or span ends that are words or Cutter numbers. The build keeps only real class numbers, completes ends that leave off the class letters, and drops the rest.
- **A heading's own class numbers come first.** LCSH and FAST records often give a class range, and it's usually much finer than the outline: "Rock music" gives ML3533.8–3534.6, while the outline only has ML3469–3541, Popular music.
- **The outline is the fallback** when a heading gives no number, and the browsing context either way.
- **The build adds each outline range's path** (for example: Literature on music, then History and criticism, then Popular music). It also links each heading's class numbers to the outline range they fall in, so a range shows the headings classed in it.
- **No generated descriptions for LCC.** The path does that job. If the eval shows otherwise, describing all 6,600 ranges would cost well under $1.

### Generated descriptions

*How the model is called, and how the sample is written, was changed by [ADR 0010](0010-description-model-calls.md). The sample test found descriptions don't help search, so [ADR 0011](0011-descriptions-stay-out-of-search.md) keeps them out.*

- **Written by Haiku 5.5** (the `vocabulary_descriptions` role) from LC's own notes, alternate forms and related terms only. That input is treated as untrusted data and kept in its own section of the prompt.
- **Some context comes from code, not the model.** For example, every LCGFT entry starts with a fixed line saying it describes what an item is, not what it's about, because LCSH and LCGFT often share a label ("Rock music" is in both).
- **Only LCSH and LCGFT get them.** FAST topical headings borrow the description of the LCSH heading they came from, and names get none. That drops the earlier $80 FAST estimate entirely.
- **Sample first, at no extra cost.** The sample test writes descriptions for a few hundred headings with a Haiku helper inside a Claude Code session (Matt's subscription), using the same prompt the build will use.
- **The full run goes through Anthropic's batch service, with caching.**
  - Batch requests cost about half as much, and the job doesn't need fast answers.
  - The shared instructions and examples sit at the start of every request, marked for caching. They're written to be over 512 tokens, which is Haiku 5.5's minimum for caching. Cache hits within a batch aren't guaranteed, so the build reports the hit rate.
  - Estimated cost: about $10–25 for LCSH and LCGFT together, depending on how often the cache hits, checked against the sample's real token counts before the run. Matt approves the run, as with any paid run over $1.
- **A narrow exception to the OpenRouter-only rule (ADR 0002) and to zero data retention (ADR 0006).** The input is LC's public notes and headings, not item content, so zero retention isn't needed. The batch call still lives in `metablue_cataloging.llm`, is set in `config/models.yaml`, and records tokens and cost like every other call. The exception covers only this offline build job; nothing in the workbench uses it.
- **Always labeled as generated**, with the model, the prompt version and the date stored beside the text. Headings with too little source material to describe are marked "thin" rather than described from the model's general knowledge.
- **Never evidence.** The gatekeeper doesn't read descriptions, and they never go into a record.
- **Searched in their own index or vector layer**, and kept in search only if the sample test shows they help (PRD open question). If they don't, they stay as reading context for people and models.

### Staying current

- A snapshot is a point in time. LCSH changes every month, and FAST's files come out about twice a year.
- Before a cataloger accepts a record, the workbench checks the few headings it uses against live id.loc.gov, and flags any that were changed or deprecated since the snapshot.
- Rebuilding a snapshot is one command, and the snapshot date travels with every suggestion.

### Attribution

- FAST's notice is shown in the workbench and included in exports, as OCLC's terms require.
- Sharing the built database file itself (for example, as a download for other libraries) counts as distributing a derived database under ODC-By, and needs the license text to go with it. That's a later decision; nothing in Phase 1 ships the file.

## Consequences

- The full description run needs an Anthropic API key on Matt's personal account, separate from OpenRouter, and the `anthropic` package. Both are set up at the build step, with Matt's OK.
- Word search needs nothing new installed. Meaning-based search waits for a measurement and Matt's OK on the new software.
- The build has to parse two source formats (MARCXML and the id.loc.gov bulk files). Tests use a few real records, small enough to commit, and never call a live service.
- The LCSH bulk download is likely over 200 MB, so it needs Matt's OK. id.loc.gov's download page sits behind a bot check, so Matt opens it in a browser first.
- The subject eval gets a search-only score: for LC's 200 test records, how many of LC's own headings appear in the shortlist. It's measured three ways: word search alone, adding descriptions, and adding meaning-based search.
- Building full headings with subdivisions (for example "Music--History and criticism") needs rules about which subdivisions may follow which headings. That's gatekeeper work and gets its own ADR. This database only supplies the subdivision records and their notes.
