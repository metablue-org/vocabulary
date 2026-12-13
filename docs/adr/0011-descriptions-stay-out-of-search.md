# 11. Generated descriptions stay out of search

Date: 2026-12-12
Status: Proposed

## Context

ADR 0002 plans a short description for each LCSH and LCGFT heading, written by a small AI model from LC's own notes, other wordings and links, and labeled as generated. It keeps descriptions in search only if a sample test shows they help. ADR 0010 settled how they're written: a script in this repository, through OpenRouter's batch service. This record covers the sample test, issue VOC #10.

**The sample.** A test is only fair if a heading's competitors have descriptions too. Describing only LC's headings for the test books would give them an edge the others don't have. So the sample took:
- LC's 546 LCSH and LCGFT headings for the 200 test books;
- every heading in the top 20 of word search or of word and meaning search, for any of the test phrases (title, summary and the model's first-round phrases: 2,491 in all).

That came to 56,455 headings.

**How they were written** (prompt version `describe-2`, Claude Haiku 5.5, 2026-12-12):
- **Thin headings:** 6,902 headings had nothing to go on beyond their wording and a broader heading. Code marked them "thin" and never sent them.
- **Described:** the other 49,553 were sent, 20 to a request. 48,784 came back described and 769 marked thin by the model. 40 came back unusable at first and were sent again.
- **A trial came first.** On 60 headings, the first version of the instructions let the model add facts of its own: one park was "built around an active volcano", though nothing in LC's entry said so. Version 2 gives examples of facts not to add, explains parts such as "Early works to 1800", and leaves broader-only headings to code. With version 2 the trial had fewer such additions, though a little background still slips in (for example, that 1964 to 1975 was "the civil rights era").
- **Cost and time:** $0.86 in all, including the trials and checks. The main batch of 49,498 headings cost $0.85 and finished in 8 minutes. Descriptions averaged 23 words.
- **Groups against one heading per request:** 175 headings were also sent one per request. That cost two-thirds more per heading ($0.029 against $0.017 per 1,000), and the descriptions were longer (31 words against 24) without saying more.

**How descriptions were searched.** Each setup searches LCSH topics and places and LCGFT genre terms:
- **word + descriptions:** a word search of the descriptions is mixed into word search's results, the way meaning search is (ADR 0008). Exact and main-heading matches stay first.
- **meaning + descriptions:** each description is one more wording of its heading in the meaning layer, so a heading is as close as its closest wording.

**Results.** These are the share of LC's 615 headings found, with every first-round phrase pooled. The baselines match the earlier measurements exactly.

| Setup | Top 5 | Top 10 | Top 20 | Top 5 with near misses |
|---|---|---|---|---|
| Word search (Phase 1) | 368 (60%) | 387 (63%) | 425 (69%) | 68% |
| Word search + descriptions | 361 (59%) | 405 (66%) | 447 (73%) | 67% |
| Word and meaning search (0.2.0 add-on) | 411 (67%) | 435 (71%) | 460 (75%) | 74% |
| Word and meaning search + descriptions | 410 (67%) | 435 (71%) | 465 (76%) | 74% |

**What happened underneath.** With word search, 43 of LC's headings moved across the top-5 line: 18 came in and 25 dropped out.
- **Gains** were mostly broad headings that a book's phrases describe in everyday words. Examples: "Day hiking", "Domestic fiction", "Essays", "Informational works", "Identity (Psychology)". Three of these weren't in the top 20 before at all.
- **Losses** came from the other side of the same effect. A description is longer than a heading and full of common words, so other headings' descriptions matched the phrases too, and pushed LC's heading down. "Multiculturalism" fell from 1st to 7th, "Biographies" from 1st to 6th, "Fiction" from 5th to 10th.
- **The net effect is churn.** That's why the top 20 improves while the top 5 doesn't. With meaning search, descriptions changed almost nothing, because the meaning layer already holds LC's other wordings, which is where most of a description's words come from.

## Options considered

| Option | For | Against |
|---|---|---|
| Add descriptions to search, and write them for every heading (about $6–8) | Word search finds 4 points more of LC's headings in the top 20 | No gain in the top 5, where a tool looks first; with meaning search, almost no gain anywhere |
| **Keep descriptions out of search; don't write the rest for now** | Nothing to pay or maintain; the sample stays for later tests | Tools get no plain-language description to read |
| Write them for every heading as reading context only | Tools and people could read them | Not shown to help yet; a cost and a monthly refresh for an unproven benefit |

## Decision

1. **Descriptions stay out of search.** They don't raise the share of LC's headings in the top 5, the measure that matters most. Meaning search (ADR 0008) already does most of what they might.
2. **The full run (VOC #11) doesn't go ahead for now.** At the sample's real cost it would be about $6–8, but nothing yet shows a benefit worth that and a refresh with each new snapshot.
3. **The script and the sample stay.** `descriptions/describe.py` and its tests remain in the repository, and the sample's descriptions are kept outside it with the snapshot. A later test can use them, for example whether a model picks better headings when it reads a description beside each search result (the second round of ADR 0009).
4. **ADR 0002's plan for descriptions is replaced by this record.** If a later test shows they help, a new record decides how to add them.

## Consequences

- The package stays as it is: no descriptions in a snapshot, and nothing new to install or pay for.
- Phase 2's description goal is met by a measured "no" rather than a feature. The plan and status say so.
- The sample showed the description script works at scale: the main batch of 49,498 headings finished in 8 minutes with every heading accounted for. Writing descriptions later would be a small, known cost.
- The finding rests on one test set of 200 books and one model. A different test set or a stronger model could change it.
