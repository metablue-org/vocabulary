# 5. Ranking search results across vocabularies

Date: 2026-12-04
Status: Proposed

## Context

[ADR 0002](0002-local-vocabulary-database.md) set how search works. It takes the best few headings in each category of each vocabulary, so topics can't crowd out places and FAST can't crowd out LCSH. It searches headings and alternate forms in separate indexes, and it combines the results by rank. This record settles three things that ADR left open, now that LCSH and LCGFT are in the database ([ADR 0004](0004-reading-lcsh-and-lcgft.md)). It covers issue VOC #4.

**1. The order of the combined list.** Search sorts the groups alphabetically: every FAST group first, then LCGFT, then LCSH. Inside each group, exact matches come first. So an exact LCSH match can come after dozens of loose FAST and LCGFT matches. A tool that reads the top of the list, or a model that weighs what it reads first, sees the weakest candidates first.

**2. Pre-combined headings.** ADR 0004 left it to this issue to decide whether LCSH's pre-combined headings ("Architecture, Domestic--English influences") need their own slots, so they don't fill the LCSH topical group.

**3. Loose matches.** Search matches headings with *any* of the phrase's words, so that a heading missing one word can still be found. As a result, most results match only part of the phrase.

**What we measured.** All on the 2026-12-03 snapshot, with two samples:

- 40 topic phrases of the kind a harness would pull from a book, such as "urban planning", "Civil War nursing", "watersheds Oregon" and "horror comics".
- 300 headings with a known right answer: 50 each from LCSH topical (simple and pre-combined), LCSH places, LCGFT, FAST topical and FAST places. Each is searched by one of LC's or OCLC's "used for" forms, both as written and with one word left out.

| Measure | Today |
|---|---|
| Results per search (40 phrases) | Median 62, from 13 groups |
| Results that contain every word of the phrase | 18% |
| Where an exact match lands, when there is one (23 of the 40 phrases) | Median 15th, worst 36th |
| Right heading in the top 10 (300 searches by a "used for" form) | 17 of 300 |
| Right heading found at all, with one word left out (169 searches) | 115 of 169 |
| LCSH topical results that are pre-combined headings | 22% |
| Time per search | 0.25 to 0.33 seconds |

## Options considered

**The order of the combined list**

| Option | For | Against |
|---|---|---|
| Alphabetical by group (today) | Simple | An exact match lands 15th on average. The right heading is in the top 10 for 17 of 300 searches |
| Groups kept together, strongest group first | Easy to read group by group | When FAST and LCSH both match exactly, the second exact match comes after the whole first group. Right heading in the top 5 for 175 of 300 |
| **Interleaved by rank: exact matches, then each group's best, then each group's second best, and so on** | What ADR 0002's "combined by rank" asks for. Right heading first in all 300 searches, and in the top 5 for 82 of 115 found with a word left out | Neighbors in the list come from different vocabularies. Each result still names its vocabulary and category, so a tool can regroup them for display |

**Pre-combined headings**

| Option | For | Against |
|---|---|---|
| **Same group as simple headings (today)** | They take 22% of LCSH topical slots, so they don't crowd simple headings out | None found |
| Their own group | Never compete with simple headings | 13 more results per search, and only 2 more right headings found out of 169 |

**Loose matches**

| Option | For | Against |
|---|---|---|
| Any word (today) | Finds headings that leave out one of the phrase's words | Only 18% of results contain every word |
| Every word only | Every result contains the whole phrase | Loses the right heading whenever the phrase has a word the heading doesn't, which is common: "Civil War nursing" against a heading that says "Medical care" |
| **Any word, but headings with every word rank first in their group** | Keeps the reach of "any word". Right heading found 151 of 169 times with a word left out (up from 115), and in the top 5 124 times (up from 82). Every-word results in the first 10: 164 of 400 (up from 129). No slower | A heading with every word but only via a weak alternate form can outrank a closer partial match. The shortlist-recall measurement will show if that matters |

## Decision

**Search returns one list, combined by rank.** Exact matches come first, then each group's best result, then each group's second best, and so on. Inside each group, headings that contain every word of the phrase come before those that contain only some. Pre-combined headings stay in the same group as simple ones.

The order in detail:

1. **Groups stay as they are:** one per vocabulary and category, with the best few kept from each (5 by default), so places and genre terms still reach the list alongside topics.
2. **Inside a group**, headings are ordered by:
   1. Exact match on the heading itself, then on an alternate form.
   2. Contains every word of the phrase (on the heading or one of its alternate forms).
   3. Combined rank from the heading index and the alternate-form index, as today.
   4. How often catalogers use the heading (WorldCat counts, where FAST gives them).
3. **Across groups**, results are interleaved:
   1. All exact matches.
   2. Then each group's first result, then each group's second result, and so on.
   3. Within one round, every-word matches come first, then the stronger text match.
4. **Headings and alternate forms stay in separate indexes,** as ADR 0002 decided.
5. **No change to the database.** This is a change to search only, so no rebuild is needed.

The `categories` filter stays. No new filters are added.

## Consequences

- **The top of the list is the strongest part.** A tool can show or send the first 10 or 20 results and keep the right heading in most cases. In the samples above, an exact match is always first.
- **Neighbors come from different vocabularies.** The FAST and LCSH forms of the same heading often sit next to each other. Each result names its vocabulary, and choosing between them is the tool's job, set by each library's policy.
- **The samples flatter the every-word rule.** In the one-word-left-out searches, every word of the search is in the right heading by design. The real test is shortlist recall on the Cataloging Assistant's 200 LC test records, a later work item. If it shows partial matches being pushed out, we revisit this rule.
- **Pre-combined headings may need another look** once real phrases are measured. Today they take about a fifth of LCSH topical slots.
- **Search speed is unchanged**, at 0.25 to 0.33 seconds a search on a laptop.
- **Tests** will cover:
  - a place and a genre term reaching the list alongside topics;
  - exact matches coming first across vocabularies;
  - every-word matches coming first inside a group;
  - interleaving by rank.
