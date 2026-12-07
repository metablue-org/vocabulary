# The subject vocabularies are complete: LCSH, LCGFT, FAST and LC Classification, version 0.1.0

Date: 2026-12-06. Phase: 1.

## What we built

One database file now holds the four vocabularies catalogers choose subjects from: the Library of Congress Subject Headings (LCSH), LC Genre/Form Terms (LCGFT), FAST and the LC Classification outline. Together that's about 1.85 million current FAST headings, 268,000 LCSH main headings, 196,000 LCSH headings with subdivisions already attached, and 2,681 genre/form terms. Each heading keeps LC's or OCLC's notes, its other wordings, its broader and related terms, and its class numbers placed in the LC outline.

A tool can now:

- **Search all four at once** with a short phrase, such as "urban planning" or "Ghosts -- Minnesota", and get a separate shortlist for each kind of choice: LCSH topics, LCSH places, LCGFT genre terms, FAST topics and so on. A cataloger picks several topics, a place or two and a genre term, each from its own list, so one kind can't crowd out another.
- **Start from an old heading.** Someone who types or copies a heading LC has since replaced gets the current one, marked as a replacement.
- **Check any heading before using it:** whether it's current, what it means, and what it's related to.
- **Depend on it.** Version 0.1.0 is tagged, and its interface is written down: what a tool calls and what comes back. The Cataloging Assistant can pin this version and know it won't change under it.

## Why it matters

**Every subject the assistant suggests will be a real, current heading.** The project's first rule is "no made-up links": an AI model may only choose headings the system actually found. This database is where they're found, and how each one is checked.

**It's built the way catalogers work.** Separate shortlists match how a record is built. Phrases written the way catalogers build headings, a main heading plus subdivisions, put the main heading near the top. And LC's way of writing places ("Santa Cruz (Calif.)") finds the right place even where FAST writes it differently.

**It's fast, free and offline.** No internet, account or paid AI call is needed to search or check a heading. Almost every search finishes in under half a second on an ordinary laptop.

## How it fits the big picture

The Cataloging Assistant breaks cataloging into small steps that propose changes for a cataloger to approve. Its subjects step will search this database for candidates and have a model choose among them; its gatekeeper will use it to confirm every subject link is real and current. With Phase 1 done, that subjects step can be built on a fixed version.

Phase 2 asks whether short, generated descriptions of headings, or search by meaning rather than by word, would find more of the right headings. This phase gives that work a baseline to beat.

## How we know it works

- **Search finds every heading by its own wording.** 900 randomly chosen headings (300 each from LCSH, LCGFT and FAST) are all found first in their shortlist.
- **It meets the speed target.** 99.8% of those searches finish in under 0.5 seconds (the target is 95%), with a typical search taking 0.05 seconds.
- **It finds LC's own choices for real books.** We searched with phrases about 200 recent books that LC cataloged: their title and subtitle, summary sentences, and phrases a model wrote from the title page and summary. Search never saw LC's headings. LC's own headings came within the first 5 of their shortlist 60% of the time, and 92% of books had at least one of LC's headings in the first 5. The first measurement was 52%. The fix for main headings (ADR 0007) brought it to 60%.
- **We know why the rest are missed.** Most misses happen because nothing about the book named the subject. In a sample of 40 misses, half were the right idea in other words ("Women saints" where LC chose "Women mystics"). That's the question Phase 2 takes up.
- **133 automated tests** run on every change, using small samples of real LC and FAST records. None of them call outside services.

**What hasn't been tested:**
- Books in other languages, and children's books.
- Phrases from a book's contents or text, which a cataloger would see.
- Whether catalogers would accept headings that differ from LC's. Two good catalogers often choose differently, so matching LC is a strict test.
- Our understanding of how catalogers use these vocabularies, which still needs checking with working catalogers.

## What it took

| Measure | Amount |
|---|---|
| Calendar time | 7 days, November 30 to December 6 |
| Active session time | about 9 hours |
| AI models | Opus 5.5 for nearly all of it |
| Model tokens | about 191 million, almost all of it the model re-reading the conversation |
| Cost at API list prices | about $86, covered by a Claude subscription |
| Paid model runs | $0.09, for the model-written phrases in the recall check |

These figures also include work on the Cataloging Assistant in the same sessions: adopting the MetaBlue handbook and building its test set of 200 LC records. Active session time counts only the stretches where messages were flowing. It leaves out reading, thinking and time away from the keyboard.

## What's next

1. **Work out FAST headings from chosen LCSH headings** by rule (VOC #18), since most records carry both.
2. **Phase 2:** test generated descriptions on a sample (VOC #9 and #10), and compare search by meaning with word search (VOC #12). The recall check measures both.
3. **For the Cataloging Assistant:** build its subjects step on version 0.1.0.
4. **Questions for catalogers:**
   - Do they accept headings that differ from LC's?
   - Do they rely on Children's Subject Headings?
   - Which vocabularies should come after LCSH and LCGFT?
