# Status

What works today. Updated with every change a user would notice.

Last updated: 2026-12-12. Current phase: **Phase 2, Better context** ([PLAN.md](PLAN.md)). Version 0.2.0 adds meaning-based search as an optional add-on. Phase 1 is done and tagged as version 0.1.0 ([delivery brief](briefs/2026-12-06-subject-vocabularies-0-1-0.md)).

## Works now

- **LCSH, LCGFT, FAST and the LC Classification outline** in one SQLite file per dated snapshot, built from LC's bulk files at id.loc.gov (MADS/RDF), OCLC's FAST MARCXML files and the outline as text. The 2026-12-03 snapshot (LC files from that day, FAST from October 2024) is 1.9 GB. Rebuilt on 2026-12-05 for the new index, it took 13 minutes 52 seconds on a laptop (the first build took 8 minutes 17 seconds).
- **LCSH** has 268,367 main headings, 196,189 pre-combined headings (which list their parts in order), 3,804 subdivision records and 7,782 deleted headings. **LCGFT** has 2,681 terms and 193 deleted ones. Each heading keeps LC's notes, alternate and earlier forms, broader and related terms, class numbers (linked to the outline), geographic area code and pattern group.
- **Narrower terms** are worked out from broader links. LC's own narrower lists (305,480 links) were checked against them: 299 have no broader link the other way.
- **LC's generated place forms** (45,284, such as "Oregon--Trail Creek Watershed (Jackson County)") are stored as other forms of their place, so searching by either form finds it.
- **FAST headings find their LCSH source** in the same database.
- **Word search returns a shortlist for each vocabulary and category** ([ADR 0005](adr/0005-shortlists-per-vocabulary.md)): LCSH first, then LCGFT, then FAST, each result with its rank in its shortlist. Exact matches come first, then headings with every word of the phrase. A phrase written as LC builds headings ("Ghosts -- Minnesota") matches with or without spaces around the dashes, and its main heading ("Ghosts") comes right after exact matches ([ADR 0007](adr/0007-main-heading-of-a-phrase.md)). A tool can ask for only the vocabularies its library uses (`vocabularies={"lcsh", "lcgft"}`, or `--vocabulary` on the command line).
- **Search meets the speed target** ([ADR 0006](adr/0006-skip-matches-on-one-common-word.md)). On the 2026-12-03 snapshot, 898 of 900 sampled headings searched by their labels finished under 0.5 seconds (99.8%; target 95%), with a median of 0.05 seconds and the slowest at 0.69 seconds. Before, on the same laptop: 94.0%, median 0.13 seconds, slowest 1.07 seconds. All 40 fixed topic phrases finish under 0.5 seconds, both on the first search after opening (median 0.10 seconds) and searched again (median 0.07 seconds).
- **Subdivision records** can be looked up, with LC's instructions for using them, but are never suggested as headings.
- **An old heading leads to the current one.** Deleted headings (161,288 in FAST, 7,782 in LCSH, 193 in LCGFT) are never suggested. Searching a deleted heading's exact wording, as copied from an older record, returns what replaced it, marked "replaced" and ranked just after exact matches. Replacements that were themselves replaced are followed. In a sample of 571 deleted wordings, 519 were already found because LCSH and the FAST files keep the old wording as another form of the new heading. This finds 47 more.
- **Source errors caught:** FAST headings marked deleted (161,288 in the October 2024 files) are kept with their replacements and never suggested. The 19 identifiers that the FAST files give to two unrelated headings each are recorded, and neither heading is suggested.
- **Shortlist recall.** For the 200 LC book records in the Cataloging Assistant's test set, `python -m metablue_vocab.recall` checks whether LC's own headings for each book come within the first 5 of their shortlist when searching with phrases about the book (it never sees LC's headings). On the 2026-12-03 snapshot, 615 of LC's headings could be scored: 483 topics, 59 places and 73 genre terms. LC's 81 name headings aren't in this database.

  | Phrases searched | Top 5 | Top 10 | Top 20 |
  |---|---|---|---|
  | Written by a model from the title page and summary | 58% | 60% | 65% |
  | Sentences of the record's summary (128 books have one) | 14% | 18% | 27% |
  | The title and subtitle | 12% | 16% | 23% |
  | All of these together | **60%** | 63% | 69% |

  The first measurement (baseline) was 52% in the top 5 with every phrase. Putting a phrase's main heading near the top (ADR 0007) raised it to 60%, mostly for topics. Of the 205 headings not in the top 20 at baseline, 185 were never named by any phrase: the title page and summary didn't say what LC saw in the book, or the model chose other words ("Neurosciences" for LC's "Neurophysiology"). In a hand sort of 40 of those misses, half were the right idea in other words, which meaning-based search or letting the model see search results might catch (VOC #12). So better phrases still matter more than search. The model phrases cost $0.03 for all 200 books.

  **Near misses** (VOC #30). The recall check also reports a second score, which counts a heading as found when search found one directly broader or narrower than it, by the links in its LCSH, LCGFT or FAST entry. Nothing is judged by a model. With every phrase, it's **68%** in the top 5, 72% in the top 10 and 77% in the top 20, against 60%, 63% and 69% strict. That's 52 more headings in the top 5: for 30 of them search found a broader heading, for 22 a narrower one. For another 33 of LC's pre-combined headings, only the main heading turned up ("Physics" for "Physics--Research"); those count in neither score. Genre terms gain most (67% to 82%), because broad LCGFT terms such as "Informational works" have many narrower ones.

  This score is a guide, not a verdict. Some near misses are close ("Energy industries" for LC's "Gas industry"), others plainly aren't what LC meant ("Cell phone novels" for "Novels", three times), and catalogers haven't yet said which they would accept. The strict score stays the main number.
- **Meaning-based search helps, in a test** (VOC #12; now offered as an add-on, below). A small AI model, run on the laptop at no cost, turns each heading and each phrase into numbers that capture its meaning, so search can find headings worded differently from the phrase. `experiments/meaning_search.py` tried two models over LCSH topics and places, LCGFT genre terms and FAST places (612,000 headings and 507,000 "used for" wordings; no names), on the same 200-book test:

  | Search | Top 5 strict | Top 10 | Top 20 | Top 5 with near misses |
  |---|---|---|---|---|
  | Word search (today) | 60% | 63% | 69% | 68% |
  | Meaning alone, light model (potion-base-8M) | 62% | 67% | 73% | 69% |
  | Word and meaning combined, light model | 67% | 71% | 75% | 74% |
  | Meaning alone, bge-small | 65% | 72% | 77% | 72% |
  | **Word and meaning combined, bge-small** | **68%** | 72% | 78% | 74% |

  Combined with bge-small, 53 of LC's headings came into the top 5 and 5 dropped out. The gains include "Ethnology--Fieldwork", "Children's theater" and "Merchandising" (from 12th to 1st). The two models found mostly the same headings (39 in common). It doesn't reach every "other words" miss: "Women mystics" still isn't found from the phrase "Women saints", which is itself a heading.

  The costs, measured on this laptop with nothing else running:
  - **Speed:** combined search finished 95.7% of 300 phrases under 0.5 seconds (bge-small; median 0.21 seconds) against 98.7% for word search, just inside the 95% target.
  - **Software:** bge-small needs PyTorch and sentence-transformers, about 500 MB; the light model needs about 30 MB of software and model.
  - **Building:** turning the headings into numbers took 2 seconds with the light model and about an hour with bge-small. The results take 1.1 GB and 1.7 GB on disk.

  How to offer it is decided in [ADR 0008](adr/0008-meaning-search-add-on.md) (VOC #34): an optional add-on using the light model. Its prepared numbers are stored compactly (0.29 GB, with no loss in the top 5), and preparing them takes 2 seconds against about 53 minutes for bge-small. Running bge-small with ONNX Runtime instead of PyTorch gave identical numbers from a much smaller install, but was no faster.
- **Meaning-based search is an optional add-on** ([ADR 0008](adr/0008-meaning-search-add-on.md), VOC #36).
  - **Installing it:** `metablue-vocabulary[meaning]` adds numpy and tokenizers. The package itself still needs nothing beyond Python.
  - **Preparing a snapshot:** `python -m metablue_vocab.meaning` downloads potion-base-8M once (30 MB, pinned to one version and checked against known checksums). It prepared all 1,119,287 wordings of the 2026-12-03 snapshot in 34 seconds, and saves them compactly in 0.29 GB next to the database.
  - **Using it:** a tool turns it on with `VocabDatabase(path, meaning=True)`, and `search`, `measure` and `recall` take `--meaning`.
  - **Measured on the 2026-12-03 snapshot:**
    - Recall with every phrase: 411 of LC's 615 headings in the top 5 (67%), 71% in the top 10 and 75% in the top 20, against 60%, 63% and 69% without it. 74% in the top 5 with near misses. The same as the experiment.
    - Own-label check: still 900 of 900 found first.
    - Speed: 99.8% of the 900 own-label searches under 0.5 seconds (median 0.09 s), and 96.7% of 300 recall phrases (median 0.15 s, against 99.0% and 0.10 s without it).
    - Memory: about 1.15 GB more while open.
  - **The method:** reproduced with numpy. It gives the same numbers as the model's own library on 20,000 sampled wordings, and the prepared numbers match the experiment's for 99.99% of wordings (the rest differ by one rounding step).
- **Searching twice finds more of LC's headings** ([ADR 0009](adr/0009-search-again.md); VOC #28). A model wrote search phrases for each of the 200 test books, then wrote more in a second round. Results, with every phrase pooled:
  - **Word search:** LC's heading in the top 5 for 70% of LC's 615 headings when the model saw its first results before the second round. That's up from 60%, and 68% when it saw none.
  - **Word and meaning search:** 76% when the model saw its first results, 75% when it saw none, and 67% with one round.
  - **The model's picks:** after seeing results, it picked 7.5 headings per book, all from those shown. 20% were LC's own, and when LC's heading was shown it was picked 84% of the time.
  - **Cost:** the second round cost under a tenth of a cent and about 4 seconds per book with a small model (about a fifth of that without the results).
  - **Tools for the test:** `python -m metablue_vocab.results` writes each phrase's top results with scope notes for a tool to show its model, and `recall --sources` scores chosen groups of phrases.
- **Generated descriptions were tested, and don't help search's top 5** ([ADR 0011](adr/0011-descriptions-stay-out-of-search.md); VOC #10). A small AI model wrote plain-language descriptions of 48,784 LCSH and LCGFT headings from LC's own notes, other wordings and links, for $0.86 in all.
  - **Word search:** LC's heading in the top 5 for 59% of LC's 615 headings with descriptions, against 60% without. The top 20 rose from 69% to 73%.
  - **Word and meaning search:** 67% in the top 5 either way, and 76% against 75% in the top 20.
  - **The script stays** (`descriptions/describe.py`, ADR 0010), and so does the sample, for later tests.
- **Other tools can depend on version 0.2.0.** The README documents the interface: open a snapshot (with or without meaning search), search it, read a heading's details, find a heading by its exact wording, and show the license notices. The package ships its type information.
- **One command checks a snapshot** against the spec's targets (`python -m metablue_vocab.measure`): it searches 300 headings per vocabulary by their own labels, times those searches and 40 fixed topic phrases (on the first search after opening, and again), and saves the results with the snapshot date.

## Not built yet

- FAST headings derived from chosen LCSH headings, by rule (VOC #18).
- Generated descriptions in a snapshot. A sample test found they don't help search's top 5 ([ADR 0011](adr/0011-descriptions-stay-out-of-search.md)), so they aren't added, and the rest aren't written for now.

## Known limits

- Only a deleted heading's exact wording leads to its replacement. Word search doesn't look at deleted headings.
- When LC replaced a heading with a name heading (2,537 LCSH headings), search can't suggest it, because names aren't in this database. Looking the old heading up still shows the replacement's identifier.
- In a phrase without dashes, a heading with every word of the phrase ranks above a closer match with fewer words. For "city planning maps", "City planning--Washington (D.C.)--Maps" comes before "City planning". Written as "City planning -- Maps", "City planning" comes first (ADR 0007).
- Spelling differences between closed and open compounds aren't matched: "Ethnology -- Field work" doesn't find LC's "Ethnology--Fieldwork".
- **Search skips some loose matches to stay fast.** In topic, place and name shortlists, a heading whose only link to the phrase is one word found in over 20,000 headings ("States", "family", "literature") is skipped, unless its exact wording is part of the phrase. On 900 sampled headings, 3% of topic and 6% of place shortlist entries changed, nearly all noise such as "Family psychotherapy" for "Joos family". Genre, time-period, event and meeting shortlists are never narrowed. The recall measurement didn't point to losses from this, but hasn't been compared with it switched off.
- Speed depends on the computer being free. With a game running, the same searches took about twice as long.
- Recall is measured on English books only, with phrases from the title page and summary. A cataloger also sees the contents and the text, which would name more of LC's topics. A model may also remember LC's headings for well-known books, which would flatter its phrases.
