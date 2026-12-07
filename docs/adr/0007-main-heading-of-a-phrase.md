# 7. A phrase's main heading comes before headings that only share its words

Date: 2026-12-06
Status: Accepted

## Context

The shortlist recall check (VOC #7) searches with phrases about 200 real books and asks whether LC's own headings for each book come near the top of their shortlist. The baseline on the 2026-12-03 snapshot was 52% in the top 5. This record covers issue VOC #24.

**Catalogers build headings from a main heading and subdivisions,** joined by double dashes: "Ghosts--Minnesota", "Housing policy--Sri Lanka". Most of these strings aren't established headings themselves. The established heading is the main heading ("Ghosts"), and the subdivisions are added by rule. So when a phrase is written this way, the main heading is very often what the cataloger wants from search. A model asked for LCSH-style phrases writes them this way too, with spaces around the dashes ("Ghosts -- Minnesota").

**Search loses the main heading.** Inside a shortlist, search puts exact matches on the whole phrase first, then headings with every word of the phrase, then the rest, scored by how well their words match ([ADR 0005](0005-shortlists-per-vocabulary.md)). No heading has both "Ghosts" and "Minnesota", so nothing is exact and nothing has every word. "Ghosts" lands among dozens of headings that share one word, such as "Ghost stories, Swedish" and "Ghost stories, Burmese", and falls out of the top 20. For "Housing policy -- Sri Lanka", unrelated Sri Lanka headings fill the list and "Housing policy" isn't in the top 20 either.

**Spaced dashes also stop exact matches.** Exact matching ignores case and spacing between words but keeps punctuation, so "Music -- Psychological aspects" didn't match the established heading "Music--Psychological aspects" exactly. It only came first because it had every word.

**How much it costs.** A hand sort of 40 randomly picked misses (of 205 headings not in the top 20) found 2 crowded out this way, about 3 points of recall. A rough trial of option A below, on all 200 books, raised recall in the top 5 from 52% to 60%. The gain is larger than the estimate because the same problem also holds headings at ranks 6 to 20 below the top 5.

## Options considered

| Option | For | Against |
|---|---|---|
| **A. When a phrase has double dashes, an exact match on its main heading comes next after exact matches on the whole phrase** | Follows how catalogers build headings. Simple and predictable: no scores to tune. Only phrases with dashes change | Helps only phrases written with dashes; "Minnesota ghosts" gains nothing. The main heading also moves up when the whole phrase does match, pushing the next heading down one place |
| B. Put an exact match on any short run of the phrase's words near the top | Helps phrases written without dashes too | Noisy: "Planning" would jump to the top for "Land use planning", ahead of the every-word match a cataloger wants |
| C. Leave search alone; each tool splits the phrase and searches the parts | Search doesn't change | Every tool has to remember to do it, and the recall check would no longer measure what tools get |
| D. Leave it | No work | Gives up about 8 points of recall in the top 5 |

## Decision

**When a phrase is written as a main heading and subdivisions joined by double dashes, search matches the whole wording exactly with or without spaces around the dashes. Then it puts the main heading, with as many of the subdivisions as an established heading has, ahead of headings that only share its words.**

1. **Splitting.** The phrase is split at each "--" and the spaces around it are ignored: "Ghosts -- Minnesota" and "Ghosts--Minnesota" are the same. A phrase without dashes is unchanged.
2. **The order inside a shortlist** becomes:
   1. exact matches on the whole wording: on the heading, then on an alternate form, then the replacement of a deleted heading with that wording (as today);
   2. the same three for the wording with its last subdivision dropped, then the last two, down to the main heading alone. These are marked "main";
   3. headings with every word of the phrase;
   4. the rest, as today.

   So "Real estate investment -- United States -- Handbooks, manuals, etc." puts "Real estate investment--United States" first and "Real estate investment" second.
3. **Only the start of the phrase counts.** A subdivision on its own ("Minnesota") is not matched this way. Places in subdivisions are a different question: most are LC name headings, which aren't in the LCSH part of the database, and LC writes some of them differently as subdivisions ("California--Santa Cruz" for "Santa Cruz (Calif.)").
4. **Each result says how it matched.** A result found this way has `matched_on` "main" and shows the wording it matched, so a tool can show the cataloger why it was suggested.
5. **No layout change.** The lookups use the exact-match indexes that already exist, so snapshots don't need rebuilding.

## Consequences

- **Recall rises.** On the same 200 books and snapshot, with every phrase pooled:

  | | Top 5 | Top 10 | Top 20 |
  |---|---|---|---|
  | Before | 52% | 58% | 67% |
  | After | **60%** | 63% | 69% |

  Topics gain most (51% to 60% in the top 5), places a little (47% to 51%), and genre terms not at all, because genre phrases rarely have dashes. Model phrases alone go from 49% to 58%. Headings not in the top 20 fall from 205 to 190.
- **What got worse.** Comparing each of the 615 headings' best place before and after: 74 moved up and 27 moved down. 49 moved into the top 5 and 2 moved out of it, each by one place ("Women--India--Social conditions--Congresses" from 4th to 6th, "Love--Religious aspects" from 5th to 6th). None left the top 20. Most drops are one place, where a main heading now sits just above the heading LC chose: "Arms control--Middle East" went from 1st to 2nd. The largest was "English language--Dictionaries--Russian", from 1st to 4th.
- **Own-label retrieval is unchanged.** All 900 sampled headings are still found first by their own label.
- **Speed is unchanged within measuring error.** The old and new search were timed back to back on the same busy laptop: the median search by label took 0.07 seconds before and 0.08 seconds after, and both met the target (98.0% and 97.9% under 0.5 seconds). Each phrase with dashes costs one or two extra exact lookups.
- **The main heading moves up even when the whole phrase matches.** For "Music -- Psychological aspects", "Music--Psychological aspects" is still first, and "Music" is now second, ahead of "Music--Performance--Psychological aspects". We think the main heading is a fair second choice.
- **Phrases without dashes still crowd.** For "city planning maps", "City planning--Washington (D.C.)--Maps" still comes before "City planning". The subjects step should write phrases the way LCSH builds headings, which our prompt already asks for.
- **Tests** cover the main heading coming before every-word matches, spaced and unspaced dashes matching exactly, the longest established part coming first, a main heading found by its alternate form, and splitting a phrase.
