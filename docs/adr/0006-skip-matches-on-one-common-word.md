# 6. Search skips headings that share only one very common word

Date: 2026-12-05
Status: Proposed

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
| **Skip on one common word, over 20,000** | Meets the target with room to spare. Topic, place and genre shortlists don't change. The 46 entries that change are names, titles, events and meetings, like "States family" for "immigration policy United States" | Country names sit just under the line (Germany 18,799), so as the vocabularies grow, one could cross it. A safeguard covers that (below) |
| Skip on one common word, over 50,000 | Changes the least | Misses the target |
| Make scoring and sorting faster without skipping anything | Results stay exactly the same | Our timings suggest it would save a little but not reach 95%. We didn't build it |

## Decision

**Search skips headings whose only link to the phrase is one very common word.** A common word is one in more than 20,000 headings. Headings that survive are scored and ranked exactly as today.

1. **Which headings are skipped.** A heading that contains a common word stays in if it also contains another word of the phrase. For "immigration policy United States", "United States" stays in, because it has both "United" and "States". "States family" is skipped, because "States" is its only link to the phrase.
2. **Phrases of one word are unchanged.** A search for "Literature" still finds every heading with "literature".
3. **Safeguard: exact wording is always kept.** Search looks up each word of the phrase, and each run of words in a row, against the exact wording of headings and alternate forms. Any heading found this way stays in, even if its only link is a common word. So "Texas history" still finds the heading "History", and a country name past the 20,000 line is still found when the phrase names it. These lookups use the exact-match indexes that already exist, so they are fast.
4. **The count is worked out at search time.** For each word, search counts headings up to 20,001 and stops. It remembers the answer while the database is open. Nothing is stored in the database, so no rebuild is needed.
5. **Both indexes skip the same way.** Headings and alternate forms use the same rule. A word's count comes from the heading index.
6. **The line of 20,000 is a setting in code,** with this record as the reason. It isn't something a tool can change at search time.

## Consequences

- **Search meets the speed target** on our tests, with 99.4% under 0.5 seconds against a target of 95%. The PR for VOC #5 will measure it again with the safeguard in place, both cold (first search after opening) and warm, on a fixed sample of phrases.
- **Results change a little.** About 2 in 100 topic-phrase shortlist entries change, all in name, title, event and meeting shortlists. Those shortlists matter less to the harnesses than topics, places and genres, which don't change.
- **We'll watch the line as the vocabularies grow.** The measurement script will show if a new snapshot slows down or if a place name crosses 20,000. The safeguard keeps exact place names, but a place inside a longer heading ("Germany--History") would then need another word of the phrase to stay in.
- **Shortlist recall may show losses we can't see yet.** VOC #7 measures how often the right headings for real records appear in the shortlist. If skipped headings turn out to matter, we raise the line or revisit this record.
- **A known weak spot stays.** For "Buddhism Japan", plain "Japan" isn't in the top 2 places today: "Japan Sea Coast (Japan)" outranks it. This change doesn't cause or fix that. VOC #7 will show if it matters.
- **Tests** will cover:
  - a heading linked only by a common word being skipped;
  - a heading with a common word and another word of the phrase staying in;
  - a one-word phrase being unchanged;
  - the safeguard keeping an exact heading whose only link is a common word.

  The test database is small, so tests set a low line.
