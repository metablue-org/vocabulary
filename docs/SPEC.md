# Spec: MetaBlue Vocabulary

What this project is for, who it serves, and how we'll know it works. How it's built is in [PLAN.md](PLAN.md), [TECH_STACK.md](TECH_STACK.md) and the [decision records](adr/).

Last reviewed: 2026-12-02.

## Summary

A local, searchable copy of the vocabularies catalogers choose headings from: FAST, LCSH, LCGFT and the LC Classification outline. It gives software, and the AI models inside it, real headings with real identifiers and the context to choose among them, without a web call for every lookup.

## The problem

- AI models asked for subject headings invent ones that look real, with identifiers that don't exist.
- A bare heading isn't enough to choose well. "Rock music" is both a subject and a genre, and the difference lives in notes and related terms.
- Tools that look up every heading on id.loc.gov are slow, and a batch of thousands of records runs into rate limits.
- The source files come in different formats (MARCXML, LC's bulk linked-data files, plain text), with their own errors: deleted headings, shared identifiers, malformed labels.

## Goals

1. Every heading a MetaBlue tool suggests comes from this database, with its identifier.
2. Each heading carries the context to choose it well: notes, alternate forms, broader, narrower and related terms, and class numbers.
3. Search finds the right headings from short topic phrases, quickly enough for an agent to call many times per record.
4. Each snapshot is dated, rebuildable with one command, and records exactly where every row came from.
5. Source errors are caught by the build, never passed on as valid headings.

## Non-goals

- Name authorities. The LC Name Authority File stays a live, cached lookup in the tools that need it. Places are the exception, through FAST's links to LC names.
- Choosing headings for a record. That's the job of the tool using the database.
- Hosting or sharing built database files. Users build their own from the source files.
- Editing vocabularies. The database is read-only.

## Who it's for

| Who | What they need |
|---|---|
| MetaBlue tools (first, the Cataloging Assistant) | A fast, read-only lookup of real headings with context |
| Developers of other library tools | The same, as a package with no dependencies |
| Catalogers, through those tools | Suggestions they can trust to be real, current headings |

## What it must do

- Build a snapshot from the original source files: FAST MARCXML, the id.loc.gov bulk files for LCSH and LCGFT, and the LCC outline.
- Store, for each heading: identifier, vocabulary, category, MARC tag, label, status (current or deprecated, with what replaced it), alternate forms, links, LC's notes and snapshot details.
- Search by words over headings and over alternate forms separately, returning the best few per category, and combine result lists by rank.
- Never suggest a deleted heading, or an identifier shared by two unrelated headings.
- Add meaning-based search or generated descriptions only if they measurably improve results.

## How we measure success

| Measure | What it means | Target |
|---|---|---|
| Real identifiers | Share of returned headings whose identifier exists in the source and is current | 100% |
| Own-label retrieval | A heading is found first when searched by its own label | 300 of 300 sampled per vocabulary |
| Shortlist recall | For the Cataloging Assistant's 200 LC test records, share of LC's own subject headings that appear in the first 5 of their shortlist | Baseline 52% on the 2026-12-03 snapshot, with every phrase source pooled (49% with model phrases alone); 60% after ADR 0007. Target to be set with the subjects step |
| Search time | Time for a typical search | Under 0.5 seconds for 95% of searches |
| Build | Time and size of a full build on a laptop | Reported for every snapshot |

## Open questions

- Which vocabularies after LCSH and LCGFT: MeSH, Homosaurus, others? (Ask catalogers.)
- ~~Do generated descriptions find better headings than plain search?~~ Not in the top 5, on a 56,000-heading sample ([ADR 0011](adr/0011-descriptions-stay-out-of-search.md)).
- ~~Which model gateway does description generation use?~~ A script here, through OpenRouter's batch service ([ADR 0010](adr/0010-description-model-calls.md)).
- Should built snapshots ever be shared, with the FAST license notice, to save libraries the build?
