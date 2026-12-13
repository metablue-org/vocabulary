# Plan

The order we build the [spec](SPEC.md) in, and how we know each phase is done. A phase is done only when every box under "Done when" is ticked, and a box is ticked only when it has been verified. Dates are targets, not promises.

Each phase is a milestone on the MetaBlue project board, and each work item becomes one or more GitHub issues.

Last reviewed: 2026-12-06.

## Phase 0: Foundation (done, December 2026)

**A tool can:** build and search a FAST and LCC snapshot.

**Done when:**
- [x] Code moved from the Cataloging Assistant with its tests ([ADR 0003](adr/0003-own-repository.md))
- [x] SPEC, PLAN, STATUS and TECH_STACK written
- [x] Checks run on every commit and in CI

## Phase 1: Subject vocabularies complete (done, December 2026)

This phase supplies the vocabulary part of the Cataloging Assistant's Phase 1.

**A tool can:** search LCSH, LCGFT, FAST and the LCC outline together and get real headings with their notes, related terms and class numbers.

**Done when:**
- [x] A snapshot holds LCSH (with subdivision records), LCGFT, FAST and the LCC outline
- [x] Own-label retrieval finds 300 of 300 sampled headings first in each vocabulary
- [x] Search time is under 0.5 seconds for 95% of a sample of searches
- [x] Shortlist recall is measured on the Cataloging Assistant's 200 LC test records and recorded as the baseline
- [x] Version 0.1.0 tagged, so the Cataloging Assistant can depend on it ([brief](briefs/2026-12-06-subject-vocabularies-0-1-0.md))

**Work items:**
1. **LCSH and LCGFT**
   - [x] Parse the id.loc.gov bulk files for LCSH and LCGFT, including notes and links ([ADR 0004](adr/0004-reading-lcsh-and-lcgft.md))
   - [x] Link LCSH and FAST headings to LCC ranges, and FAST places to LC names
   - [x] Mark deprecated headings with what replaced them
2. **Search**
   - [x] Search across all four vocabularies, best few per category, combined by rank ([ADR 0005](adr/0005-shortlists-per-vocabulary.md))
   - [x] Speed check on broad and cold searches, and a fix if needed ([ADR 0006](adr/0006-skip-matches-on-one-common-word.md))
3. **Measurement**
   - [x] Own-label retrieval and search-time checks as a repeatable script
   - [x] Shortlist recall against the Cataloging Assistant's test records
4. **Release**
   - [x] Package interface documented (what a tool calls, what comes back), and version 0.1.0 tagged

## Phase 2: Better context (January 2027)

**A tool can:** read a short, labeled description of each LCSH and LCGFT heading, and find more of the right headings by meaning or by searching again, if these help.

**Done when:**
- [x] The recall check also gives partial credit when search finds a heading one step broader or narrower than LC's, using LCSH's own links, and every Phase 2 measurement reports it next to the strict score (VOC #30)
- [x] A decision record chooses how description generation calls models (VOC #9: a script here, through OpenRouter's batch service; [ADR 0010](adr/0010-description-model-calls.md))
- [x] Descriptions for a fair sample of headings are tested in word search and meaning search, against both without them, and the result recorded (VOC #10: 56,455 headings for $0.86; no gain in the top 5, so descriptions stay out of search; [ADR 0011](adr/0011-descriptions-stay-out-of-search.md))
- [x] If they help: the owner approves the full run (estimated $8-15) and descriptions are added to search; if not, they stay as reading context only (they didn't help, so the rest aren't written for now and VOC #11 is closed; ADR 0011)
- [x] Meaning-based search is measured against word search, and kept only if it's better (VOC #12: combined search raised the top 5 from 60% to 67%; offered as an optional add-on in version 0.2.0, [ADR 0008](adr/0008-meaning-search-add-on.md))
- [x] Letting an agent see search results and search again is measured on the 200-book recall check, against the Phase 1 result and meaning-based search, with its cost per book, and a decision record says whether to adopt it (VOC #28: a second round after seeing the results raised the top 5 from 60% to 70%, or 76% with meaning search, at under a tenth of a cent per book; [ADR 0009](adr/0009-search-again.md))

## Later

- More vocabularies (MeSH, Homosaurus, LCDGT, others) if catalogers ask.
- A refresh process for LCSH's monthly changes.
