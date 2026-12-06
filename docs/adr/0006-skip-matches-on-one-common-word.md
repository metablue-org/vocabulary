# 6. In big shortlists, search skips headings that share only one very common word

Date: 2026-12-05
Status: Accepted

## Context

The spec's target is that 95% of searches finish in under 0.5 seconds ([SPEC](../SPEC.md)). The measurement script added for VOC #6 shows search misses it. On the 2026-12-03 snapshot, about 92% of searches finish in time. The slowest take over a second. This record settles how to fix that. It covers issue VOC #5.

**Why some searches are slow.** Search matches headings that contain *any* of the phrase's words ([ADR 0005](0005-shortlists-per-vocabulary.md)). For most words that means a few hundred headings. Some words appear in tens of thousands of headings:

| Word | Headings that contain it |
|---|---|
| States | 60,095 |
| United | 33,505 |
| New | 28,358 |
| Literature | 23,139 |
| Germany | 18,799 |
| France | 17,431 |
| Japan | 13,052 |

A phrase with one of these words, like "Pension trusts--Investments--Law and legislation--United States", pulls in every heading that has "United" or "States". Finding them is quick, about 0.01 seconds. The slow part is giving each one a score and sorting it into its vocabulary and category, which takes about 0.3 to 0.4 seconds per index. Almost none of those headings make a shortlist. A heading whose only link to the phrase is "States" is rarely what a cataloger wants.

**What we measured.** All on the 2026-12-03 snapshot, 1,409 searches:

- 900 headings searched by their own wording (300 each from LCSH, LCGFT and FAST);
- 300 headings searched by a "used for" form, and 169 of those forms with one word left out (the known-answer sample from ADR 0005);
- the 40 topic phrases from ADR 0005, whose 2,298 shortlist entries show how much results change.

Every option below kept the known answers the same as today: 900 of 900 first, 300 of 300 in the shortlist, and 153 of 169 with a word left out. They differ in speed and in how much the topic-phrase shortlists change.

## Options considered

| Option | Searches under 0.5 s | Slowest | Topic-phrase shortlist entries that change |
|---|---|---|---|
| Today | 93.6 to 93.8% | 1.05 to 1.20 s | None |
| Keep only the best 2,000 matches before sorting | 100% | 0.48 s | 701 of 2,298 |
| Keep only the best 500 matches before sorting | 100% | 0.48 s | 1,208 of 2,298 |
| Skip headings that share only one common word, "common" meaning in over 10,000 headings | 100% | 0.46 s | 401 of 2,298 |
| **The same, with "common" meaning in over 20,000 headings** | **99.4%** | **0.65 s** | **46 of 2,298** |
| The same, with "common" meaning in over 50,000 headings | 94% | 1.06 s | 27 of 2,298 |

The ranges for today come from separate runs of the same test.

| Option | For | Against |
|---|---|---|
| Keep only the best few thousand matches | Simple, and the fastest | Places and genre terms score lower than topics, so they are cut first. At 2,000, it changed 3 in 10 place and genre entries and emptied 13 place or genre shortlists, such as the LCGFT shortlists for "Navajo Indians" and "economic history Great Britain". At 500 it emptied 47. It can't tell a weak match from a real one with a low score |
| Skip on one common word, over 10,000 | Fastest of the skip options | Common place names count as common words, so place shortlists empty. "Buddhism Japan" loses Japan |
| **Skip on one common word, over 20,000** | Meets the target with room to spare. Topic and place shortlists don't change. Most of the 46 entries that change are names, titles, events and meetings, like "States family" for "immigration policy United States" | Genre shortlists change for 2 phrases. Country names sit just under the line (Germany 18,799), so as the vocabularies grow, one could cross it. A safeguard covers that (below) |
| Skip on one common word, over 50,000 | Changes the least | Misses the target |
| Make scoring and sorting faster without skipping anything | Results stay exactly the same | Our timings suggest it would save a little but not reach 95%. We didn't build it |

**A closer look after the decision.** Building the fix, we compared shortlists before and after for all 900 sampled headings, not just the 40 phrases. Their wording is full of common words ("family", "law", "language", "Church"), so they show the losses better:

| Shortlists | Entries that change, of those shown today | Shortlists left empty |
|---|---|---|
| Topics (LCSH and FAST) | 258 of 8,489 (3%) | 5 |
| Places (LCSH and FAST) | 456 of 7,225 (6%) | 53 |
| Genre terms (LCGFT and FAST) | 692 of 5,907 (12%) | 84 |
| Names, titles, events, meetings and time periods | 2,359 of 26,720 (9%) | 307 |

Most of what drops out is noise: "Family psychotherapy" for "Joos family", "Virginia--Falls Church" for "Lectionary preaching--Catholic Church". But genre terms are often linked to a topic by exactly one common word, and some of those are right. "Bowring family" lost "Family histories" and "Genealogical tables". "Marriage law--Germany (West)" lost "Law commentaries" and "Law reviews".

Genre lists are small: 2,681 LCGFT terms and 3,696 FAST genre headings, against 440,000 FAST topics and 760,000 FAST personal names. The slowness comes from the big lists. So we tested leaving the small lists alone: any shortlist with under 10,000 headings is never narrowed.

| | Today | Skip in every shortlist | Skip only in big shortlists |
|---|---|---|---|
| Searches under 0.5 s (940 searches) | 94.1 to 94.6% | 99.3% | 98.7% |
| Slowest | 1.03 to 1.71 s | 0.70 s | 0.78 s |
| Genre entries that change (900 headings) | None | 692 of 5,907 | None |
| Topic and place entries that change | None | 714 of 15,714 | The same 714 |

Finding a small list's headings quickly needs a new index on vocabulary and category, which means rebuilding the snapshot.

## Decision

**In big shortlists, search skips headings whose only link to the phrase is one very common word.** A common word is one in more than 20,000 headings. A big shortlist is one with 10,000 headings or more. Headings that survive are scored and ranked exactly as today.

1. **Which headings are skipped.** A heading that contains a common word stays in if it also contains another word of the phrase. For "immigration policy United States", "United States" stays in, because it has both "United" and "States". "States family" is skipped, because "States" is its only link to the phrase.
2. **Phrases of one word are unchanged.** A search for "Literature" still finds every heading with "literature".
3. **Safeguard: exact wording is always kept.** Search looks up each word of the phrase, and each run of words in a row, against the exact wording of headings and alternate forms. Any heading found this way stays in, with all its alternate forms, even if its only link is a common word. So for "Texas literature" ("literature" is in over 20,000 headings) search still considers the heading "Literature", and a country name past the line is still considered when the phrase names it. Kept headings are scored as today. They still have to rank in the top few to reach a shortlist. These lookups use the exact-match indexes that already exist, so they are fast.
4. **Small shortlists are never narrowed.** On the 2026-12-03 snapshot these are LCGFT, FAST genre, chronological, event and meeting headings, and LCSH titles and meetings. Every heading in them that matches any word of the phrase is scored, as before. Topics, places, personal and corporate names, and FAST titles are big.
5. **The counts are worked out at search time.** For each word, search counts headings up to 20,001 and stops, and it remembers the answer while the database is open. Which shortlists are small is worked out the same way, once per opening, counting each up to 10,000.
6. **A new index on vocabulary and category** makes finding a small list's headings take milliseconds instead of seconds. It changes the database layout (version 4), so snapshots are rebuilt. The 2026-12-03 snapshot was rebuilt from the same files with `--replace`; its headings are unchanged.
7. **Both indexes skip the same way.** Headings and alternate forms use the same rule. A word's count comes from the heading index.
8. **The lines of 20,000 and 10,000 are settings in code,** with this record as the reason. A tool can't change them at search time.

## Consequences

- **Search meets the speed target.** Measured with the safeguard and the small-list rule on the rebuilt 2026-12-03 snapshot, on an idle laptop:

  | Searches | Before: under 0.5 s | After: under 0.5 s | Median, before and after | Slowest, before and after |
  |---|---|---|---|---|
  | 900 sampled headings, by their own labels | 94.0% | 99.8% | 0.13 s, 0.05 s | 1.07 s, 0.69 s |
  | 40 topic phrases, first search after opening | 95% | 100% | 0.17 s, 0.10 s | 0.90 s, 0.37 s |
  | 40 topic phrases, searched again | 95% | 100% | 0.16 s, 0.07 s | 0.81 s, 0.31 s |

  Every sampled heading is still found first by its own label. Speed depends on the computer being free: with a game running, the same searches took about twice as long.
- **Results change a little in the big shortlists.** On 900 sampled headings, 3% of topic entries and 6% of place entries change, nearly all noise. Genre, time-period, event and meeting shortlists don't change.
- **Small shortlists are listed when first needed.** Search puts their headings in a temporary table in memory, about 58,000 ids, once per opening. That takes a fraction of a second and makes checking them free afterwards.
- **The build had to change too.** With the new index and before the database gathers its statistics, SQLite chose to link LC's broader and related terms by vocabulary instead of by wording, which would have taken hours. The build now tells it to use the wording index, and a test checks the choice.
- **We'll watch the line as the vocabularies grow.** The measurement script will show if a new snapshot slows down or if a place name crosses 20,000. The safeguard keeps exact place names, but a place inside a longer heading ("Germany--History") would then need another word of the phrase to stay in.
- **Shortlist recall may show losses we can't see yet.** VOC #7 measures how often the right headings for real records appear in the shortlist. If skipped headings turn out to matter, we raise the line or revisit this record.
- **A known weak spot stays.** For "Buddhism Japan", plain "Japan" isn't in the top 2 places today: "Japan Sea Coast (Japan)" outranks it. This change doesn't cause or fix that. VOC #7 will show if it matters.
- **Tests** cover:
  - a heading linked only by a common word being skipped;
  - a heading with a common word and another word of the phrase staying in;
  - a one-word phrase being unchanged;
  - the safeguard keeping an exact heading whose only link is a common word;
  - a small shortlist never being narrowed, while a big one is.

  The test database is small, so tests set a low line.
