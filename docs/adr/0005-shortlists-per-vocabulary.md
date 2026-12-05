# 5. Search returns a shortlist for each vocabulary

Date: 2026-12-04
Status: Proposed

## Context

[ADR 0002](0002-local-vocabulary-database.md) set how search works:
- It takes the best few headings in each category of each vocabulary, so topics can't crowd out places and FAST can't crowd out LCSH.
- It searches headings and alternate forms in separate indexes, and combines the two by rank.

LCSH and LCGFT are now in the database ([ADR 0004](0004-reading-lcsh-and-lcgft.md)). This record settles how results come back. It covers issue VOC #4.

**How catalogers use these vocabularies.** Search should hand a tool what a cataloger fills in. This is our understanding of current practice in academic libraries, to be confirmed with working catalogers:

- **LCSH and FAST are used together, not one or the other.** FAST is built from LCSH: it splits an LCSH string into separate topic, place, time and form headings. OCLC adds FAST headings automatically to WorldCat records that have LCSH. So most records carry the cataloger's LCSH headings and FAST headings derived from them. A few libraries and collections use FAST alone.
- **A record gets several subject headings.** LC's guidance is about six for most books, sometimes more. Places are subjects too, on their own or inside a longer heading.
- **LCGFT terms say what the item is** (a cookbook, a graphic novel), not what it is about. They go in their own field, usually one or two per record.
- **A record gets one LC class number,** because the book sits in one place on the shelf. The first subject heading usually matches it. LCSH records often carry their own class numbers, and the database already returns them with each heading.
- **Names as subjects** come from the LC Name Authority File, which this database doesn't hold (ADR 0002).

So a tool needs a separate shortlist for each kind of choice. One list mixing every vocabulary isn't what it needs.

**What search does today.**
- It returns one flat list, sorted by group in alphabetical order: all of FAST's groups first, then LCGFT, then LCSH.
- Inside each group, exact matches come first.
- It matches headings with *any* of the phrase's words, so that a heading missing a word can still be found.
- It can't be limited to one vocabulary.
- LCC is not searched by phrase.

**What we measured.** All on the 2026-12-03 snapshot, with two samples:

- 40 topic phrases of the kind a harness would pull from a book, such as "urban planning", "Civil War nursing", "watersheds Oregon" and "horror comics".
- 300 headings with a known right answer: 50 each from LCSH topical (simple and pre-combined), LCSH places, LCGFT, FAST topical and FAST places. Each is searched by one of LC's or OCLC's "used for" forms. The 169 forms of three words or more are also searched with one word left out.

| Measure | Today |
|---|---|
| Results per search (40 phrases) | Median 62, from 13 groups |
| Results that contain every word of the phrase | 18% |
| Right heading in the shortlist, searched by a "used for" form as written | 300 of 300, first in its group |
| Right heading in the shortlist, with one word left out | 115 of 169 |
| LCSH topical results that are pre-combined headings | 22% |
| Time per search | 0.25 to 0.33 seconds |

## Options considered

**How results come back**

| Option | For | Against |
|---|---|---|
| One flat list, groups in alphabetical order (today) | Simple | Reads like a ranking across vocabularies, which it isn't. An exact LCSH match comes after dozens of loose FAST and LCGFT matches |
| One list interleaved by rank: exact matches, then each group's best, then each group's second best | The strongest results come first | Mixes choices a cataloger makes separately. A tool picking LCSH headings has to sort them back out |
| **A shortlist for each vocabulary and category, in a fixed order, with each result's rank in its shortlist** | Matches how a record is built: several LCSH headings, one or two LCGFT terms, FAST from LCSH. A tool can ask for only the vocabularies its library uses | A tool that wants one list has to merge them itself |

**Pre-combined headings** (left open by ADR 0004)

| Option | For | Against |
|---|---|---|
| **Same shortlist as simple headings (today)** | They take 22% of LCSH topical slots, so they don't crowd simple headings out | None found |
| Their own shortlist | Never compete with simple headings | 13 more results per search, and only 2 more right headings found out of 169 |

**Loose matches**

| Option | For | Against |
|---|---|---|
| Any word (today) | Finds headings that leave out one of the phrase's words | Only 18% of results contain every word |
| Every word only | Every result contains the whole phrase | Loses the right heading whenever the phrase has a word the heading doesn't, which is common: "Civil War nursing" against a heading that says "Medical care" |
| **Any word, but headings with every word rank first in their shortlist** | Keeps the reach of "any word". Right heading in the shortlist 151 of 169 times with a word left out (up from 115). No slower | A heading with every word but only via a weak alternate form can outrank a closer partial match. The shortlist-recall measurement will show if that matters |

## Decision

**Search returns a shortlist for each vocabulary and category.** Inside each shortlist, exact matches come first, then headings that contain every word of the phrase. A tool can ask for only the vocabularies it uses.

1. **One shortlist per vocabulary and category,** with the best few in each (5 by default), so places and genre terms reach the tool alongside topics. Pre-combined headings share the topical shortlist with simple ones.
2. **A fixed order of shortlists:**
   1. Vocabularies: LCSH, then LCGFT, then FAST.
   2. Categories within each: topical, geographic, genre/form, chronological, event, then names and titles.

   This keeps the output predictable. It doesn't rank one vocabulary above another.
3. **Each result carries its rank in its shortlist** (1 is best), as well as its vocabulary and category.
4. **Inside a shortlist,** headings are ordered by:
   1. Exact match on the heading itself, then on an alternate form.
   2. Contains every word of the phrase (on the heading or one of its alternate forms).
   3. Combined rank from the heading index and the alternate-form index, as today.
   4. How often catalogers use the heading (WorldCat counts, where FAST gives them).
5. **A `vocabularies` filter,** next to the existing `categories` filter. For example, a library that uses LCSH and LCGFT asks for those two.
6. **Headings and alternate forms stay in separate indexes,** as ADR 0002 decided.
7. **No change to the database.** This changes search only, so no rebuild is needed.

**What search is not for:**
- **FAST, for libraries that use LCSH.** FAST headings for a record come from its chosen LCSH headings by rule. The database already stores each FAST heading's link to its LCSH source. That conversion is code, not search or a model, and gets its own issue. Searching FAST directly stays available for libraries that use FAST alone.
- **LCC.** The class number comes from the class numbers of the chosen main heading, with the outline as the fallback and for browsing. Search doesn't look up LCC by phrase.

## Consequences

- **Search finds, the agent chooses.** Search's job is a shortlist that contains the right headings somewhere. The harness or agent reads it with each heading's notes and related terms and picks, and the gatekeeper checks the picks. Rank shows order within a shortlist only. It isn't a confidence score.
- **Shortlist recall decides what's next.** Shortlist recall means how often the right headings for real records appear in the shortlist. It is measured on the Cataloging Assistant's 200 LC test records, a later work item. If word search alone misses too many, meaning-based search (Phase 2 in ADR 0002) moves earlier. That needs new software and the owner's OK, and it can stay in the same SQLite file.
- **The samples flatter the every-word rule.** In the one-word-left-out searches, every word of the search is in the right heading by design. If shortlist recall shows partial matches being pushed out, we revisit this rule.
- **Pre-combined headings may need another look** once real phrases are measured.
- **Our understanding of cataloging practice needs checking** with working catalogers. If more libraries use FAST alone than we think, FAST search matters more and the fixed order may change.
- **Search speed is unchanged**, at 0.25 to 0.33 seconds a search on a laptop.
- **Tests** will cover:
  - a place and a genre term reaching their shortlists alongside topics;
  - the fixed order of shortlists, and rank within each;
  - every-word matches coming before partial ones;
  - the `vocabularies` filter.
