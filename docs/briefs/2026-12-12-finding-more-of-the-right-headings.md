# Finding more of the right subject headings: Phase 2

Date: 2026-12-12. Phase: 2.

## Where Phase 1 left off

Phase 1 built a local, searchable copy of LCSH, LCGFT, FAST and the outline of the LC Classification, so that an AI agent can suggest only headings that exist and are still in use. We tested it on 200 books LC cataloged between 2022 and 2024. For each book, search got only what someone would know before cataloging it: the title, the publisher's summary, and short topic phrases an AI model wrote from those two. Of LC's 615 headings for those books, 60% appeared in the top 5 results.

Most misses happened in one of two ways:
- the AI described the subject in other words, such as "Women saints" where LC chose "Women mystics";
- nothing in the title or summary mentioned the subject at all.

Phase 2 worked on the first kind. It tried three ideas, each measured on the same 200 books, and made the score itself fairer.

## What we tried, and what we found

| Idea | LC's headings in the top 5 | What we decided |
|---|---|---|
| Phase 1 search (matching words) | 60% | The baseline |
| Searching by meaning as well as by words | **67%** | Offered as an optional add-on in version 0.2.0 |
| Letting the AI see its first results and search again | **70%**, or **76%** together with meaning search | Recommended for tools built on this |
| Adding short AI-written descriptions of each heading | No gain (59%, or 67% with meaning search) | Not used in search |

**1. A fairer score.** The test counts a heading as found only if it's exactly LC's. Phase 2 adds a second score that also counts a heading one step broader or narrower than LC's, using the links in LC's own entries. With that, Phase 1's 60% becomes 68%. Some of those near misses are close ("Energy industries" for LC's "Gas industry"), and others plainly aren't what LC meant. Catalogers haven't yet said which they would accept, so the strict score stays the main number. Every result here is reported both ways.

**2. Searching by meaning.** A small AI model, run on your own computer for free, turns each heading and each search phrase into a list of numbers that captures its meaning. Search can then find "Streetscapes (Urban design)" from the phrase "townscape", though the two share no words. Combined with word search, this raised LC's headings in the top 5 from 60% to 67%.
- **It's optional.** A library or tool turns it on with one extra install and one setup step. It needs about 0.3 GB of disk and no internet connection after setup.
- **Search stays fast.** About 97% of the test searches took under half a second, against 99% with words alone.

**3. Searching twice.** After a first round of searches, the AI is shown what it found, with each heading's scope note. It then picks the headings that fit and writes new phrases for what's missing.
- **The gain:** on its own, this raised the top 5 to 70%. With meaning search, it reached 76%, the best result of the phase.
- **The cost:** under a tenth of a cent per book with a small, low-cost AI model.
- **Where the gain comes from:** mostly from asking a second time at all. Showing the results added another 1 to 2 points.
- **The picks are only suggestions.** The AI can pick only from headings it was shown. When LC's heading was among them, it picked it 84% of the time, but most of its picks weren't LC's.

This project doesn't run the AI itself. It supplies the search results, and a separate tool that has the AI connection does the rest.

**4. Generated descriptions.** We had planned a short, plain-language description of each heading, written by an AI model from LC's own notes and labeled as AI-written. We tested them before paying to write them for every heading.
- **The test:** descriptions for a fair sample of about 49,000 headings, including every heading that competes with LC's for these books. They cost 86 cents to write.
- **The result:** they didn't raise LC's headings in the top 5. They mostly reword LC's own alternate wordings, which meaning search already uses. Their extra words also pushed some good headings down: "Multiculturalism" fell from 1st to 7th.
- **The decision:** descriptions aren't used in search, and we aren't writing the rest for now. The tool that writes them, and the sample, stay for later tests.

## What a tool can do now

- **Search by meaning as well as words** (version 0.2.0, optional), so a heading in different words from the phrase can still turn up.
- **Run two rounds of search** with its AI model, using results this project supplies, including each heading's scope note.
- **Report a fairer score** on its own test books, with near misses counted next to the strict score.

## Why it matters

**More of the right headings near the top means less searching for the cataloger.** With meaning search and a second round, three in four of LC's headings were among the top 5 suggestions of their kind, against three in five in Phase 1. Every suggestion is still a real heading that's still in use.

**Each change was measured before it was adopted.** One idea was dropped because the test showed no gain, before it cost more than a dollar.

**It's still free and offline.** Everything except the AI's phrases runs on a library's own computer. Meaning search costs nothing to run, and the second round costs a fraction of a cent per book.

## How we know it works, and where it falls short

**Automated tests.** 175 small automated checks now run every time the code changes, up from 133. They never depend on LC's or OCLC's websites, or on any AI service. Tests for the description tool use one real recorded reply.

**The same test throughout.** Every result above uses the same 200 books, the same 615 headings and the same copy of the vocabularies (December 3, 2026). Before testing anything new, each measurement reproduced the earlier baseline exactly.

**Limits:**
- **One test set:** 200 books, all cataloged by LC. A heading a cataloger might accept, but LC didn't choose, counts as a miss.
- **One AI model:** all of the AI work used one small, low-cost model. A stronger one might do better.
- **Gaps carried over from Phase 1:** books in other languages, children's books, and other schemes (Dewey, BISAC, MeSH, LC's Children's Subject Headings) aren't tested yet.
- **Subjects nothing mentions:** the second kind of miss is still there. If the title and summary don't name a subject, no search finds it.
- **FAST:** this means only the FAST subject headings OCLC publishes as open data. Meaning search covers FAST places but not FAST topics yet.

## What it took

| | |
|---|---|
| Calendar time | 6 days, December 7 to 12 |
| Active session time | about 4 hours |
| AI models | Opus 5.5 for the building; Claude Haiku 5.5 for the paid test runs |
| Model tokens | about 103 million, almost all of it the model re-reading the conversation |
| Cost at API list prices | about $43, covered by a Claude subscription |
| Paid model runs | $1.24: 38 cents for the search-twice test, 86 cents for the description sample |

These figures include other MetaBlue work done in the same sessions. Active session time counts only stretches where messages were flowing. It leaves out reading, thinking, time away from the keyboard and long test runs.

## What's next

1. **Use it in a working tool.** The next step is a cataloging tool built on this project. Using it for real will show what else search needs, and changes here will follow from that.
2. **Give search better clues about the book.** The table of contents, jacket text or a few pages could reach subjects the title and summary don't mention. That work belongs to the tools that read the book. This project can measure whether it helps.
3. **Small fixes**, such as matching "Field work" with LC's "Fieldwork", and deriving FAST headings from chosen LCSH headings.
4. **Keeping the copy current**, with a way to apply LCSH's monthly changes.
5. **Ask working catalogers**, once there's a complete tool to show them.
   - Which near misses would they accept?
   - What should a good list of suggestions look like?
   - Which schemes matter after these?

   Their answers will set a target. Until then, the strict score against LC's own headings is the measure.

*Updated 2026-12-13: cataloger feedback moved to after a complete tool exists, so building doesn't wait for it.*

The decisions behind this phase are recorded in ADRs [0008](../adr/0008-meaning-search-add-on.md) (meaning search), [0009](../adr/0009-search-again.md) (searching twice), [0010](../adr/0010-description-model-calls.md) and [0011](../adr/0011-descriptions-stay-out-of-search.md) (descriptions).
