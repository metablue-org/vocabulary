# Subject vocabularies for AI agents: version 0.1.0

Date: 2026-12-06. Phase: 1.

## The problem this addresses

Subject cataloging is where AI has disappointed catalogers most. People have asked AI chatbots for Library of Congress subject headings, and published tests found invented headings, headings too broad to use, and little time saved (see Sources). A model working from memory can't know whether a heading exists, whether it's still in use, or whether it's the most specific one available.

This phase builds the foundation for a different approach. The agent searches a local copy of the real vocabularies and chooses only from what it finds, so every heading it suggests exists. We're not the first to try this. In [LLMs4Subjects](https://aclanthology.org/2025.semeval-1.328), a 2025 research competition, teams built AI systems that chose subject headings from the German National Library's authority file (the GND) for records from TIB, Germany's national library of science and technology. This project makes the approach openly available for the vocabularies most US academic libraries use.

## What we built

One database file, which anyone can build on their own computer, holds:

- **LCSH,** the Library of Congress Subject Headings: about 268,000 headings, plus 196,000 that come with subdivisions already attached;
- **LCGFT,** LC Genre/Form Terms: 2,681 terms;
- **FAST,** the subject headings OCLC publishes as open data: about 1.85 million;
- **the outline of the LC Classification:** about 6,600 class ranges.

These are the subject vocabularies most US academic library catalogers choose from. Many libraries also use other schemes, which this version doesn't include.

For each heading, the database keeps:
- what the heading covers, from the notes in its LCSH, LCGFT or FAST entry;
- its other wordings;
- the broader and related headings it connects to;
- the LC class numbers that go with it.

A tool can now:

- **Search all four vocabularies at once.** Give it a short phrase, such as "urban planning", and get back the best-matching headings: by default the top 5 of each kind, in separate lists for LCSH topics, LCSH places, LCGFT genre terms, FAST topics and so on. Separate lists mean a long run of topics can't push the places or genre terms out of view.
- **Lead from an old heading to its replacement,** when LC has replaced it.
- **Check a heading before using it:** whether it's still in use, what it covers, and how it relates to other headings.
- **Rely on a fixed version.** Version 0.1.0 is published with a written description of what it offers, so tools built on it won't break unexpectedly.

## Why it matters

**Every heading an agent finds this way exists and is still in use.** That's the starting point for any tool that wants AI help with subjects without making catalogers check every suggestion against the authority files.

**It's meant to support catalogers, not replace them.** We built it to support AI assistants that suggest headings for a cataloger to approve. Our understanding of how catalogers use these vocabularies still needs checking, and we'll build in what working catalogers tell us.

**It's free and runs offline.** Searching and checking headings needs no internet connection, account or paid AI service. Almost every search takes under half a second.

**It handles the data carefully.**
- LCSH, LCGFT and the LC Classification outline come from the Library of Congress and are in the public domain in the US.
- FAST means only the FAST subject headings OCLC publishes as open data, used under their attribution license. The project doesn't use or share WorldCat bibliographic records or any other OCLC data.
- The project doesn't share a ready-made database either. Each person builds their own from the published files.

## What it's meant to support

It can support any community project that needs an AI agent to choose subject headings from LCSH, LCGFT or FAST, or to find where a book fits in the LC Classification. Such an agent would use it three ways:
1. search it for candidate headings;
2. pick among them using what each heading covers and how it relates to others;
3. check its final choices here before a cataloger sees them.

## How we know it works, and where it falls short

**Automated tests.** Every time the code changes, 133 small automated checks run on their own. Each one confirms that something still works as promised: for example, that a heading LC has retired is never suggested, or that a place written LC's way is still found. They catch mistakes before anyone downloads a new version. They use small saved samples of real LCSH and FAST entries, so they never depend on LC's or OCLC's websites being available.

**Search finds every heading by its own wording.** We picked 900 headings at random, 300 each from LCSH, LCGFT and FAST. Searching each one's exact wording found it first every time, and 99.8% of those searches took under half a second.

**Does it find the headings LC chose for real books? Partly.**
- **What we searched for.** We took 200 books LC cataloged between 2022 and 2024. LC gave them 615 headings that are in this database, about 3 per book. Names of people and organizations aren't in it, so they weren't counted.
- **What search was given.** For each book, we searched using only what someone would know before cataloging it: the title, the publisher's summary, and short topic phrases an AI model wrote from those two. Search never saw LC's headings.
- **What we checked.** Whether each of LC's headings appeared among the top 5 results of its kind.

We counted the results two ways:

| Counted by | Result |
|---|---|
| Heading | **60%** of LC's 615 headings appeared in the top 5 (368 of them). It was 52% before an improvement made during this phase. |
| Book | **92%** of books had at least one of their LC headings in the top 5 (182 of 198 books; 2 had no headings we could count). |

In other words, a cataloger using an agent built on this would usually see at least one of LC's choices near the top, but would often have to find the rest another way.

That's a starting point, not a finished result. The test is strict. A heading a cataloger might accept but LC didn't choose counts as a miss, and two good catalogers often choose differently.

Most misses happened because nothing we searched with named the subject. Either the title and summary didn't mention it, or the AI described it in other words: "Women saints" where LC chose "Women mystics". The next phase works on exactly that.

**Not tested yet:**
- books in languages other than English, and children's books;
- clues from more of the book, such as its table of contents, which a cataloger would see;
- whether catalogers accept headings that differ from LC's;
- other schemes, such as Dewey, BISAC, MeSH and LC's Children's Subject Headings, which aren't included.

## What it took

| | |
|---|---|
| Calendar time | 7 days, November 30 to December 6 |
| Active session time | about 9 hours |
| AI models | Opus 5.5 for nearly all of it |
| Model tokens | about 191 million, almost all of it the model re-reading the conversation |
| Cost at API list prices | about $86, covered by a Claude subscription |
| Paid model runs | $0.09, for the AI-written phrases in the 200-book test |

These figures also include other MetaBlue work done in the same sessions, including the 200-book test set. Active session time counts only the stretches where messages were flowing. It leaves out reading, thinking and time away from the keyboard.

## What's next

The main goal is to raise how often the right headings appear near the top. Each idea below will be measured with the same 200-book test, so we'll know which ones help.

1. **Give search better clues about the book.** About a third of the misses we checked were subjects nothing in the title or summary mentioned. A cataloger would also look at the table of contents, the jacket text or a few pages. We'll test whether short clues drawn from those find more of LC's headings. The clues would be used only to find headings, kept within copyright limits, and not stored.
2. **Search by meaning, not just by words,** so "Women saints" can find "Women mystics". In a hand check of 40 misses, half were the right idea in other words, so that's the most this could help with.
3. **Let the agent look at the results and search again** with better wording. This may catch many of the same misses at lower cost.
4. **Write short descriptions of each heading** from LC's notes, labeled as AI-generated, to help tell similar headings apart.
5. **Make small search fixes,** such as matching "Field work" with "Fieldwork".
6. **Ask working catalogers:**
   - Which near misses would they accept?
   - What should a good result look like?
   - Which schemes matter after these?

   We'll set a target once we've heard from them.

## Sources

- Chow, Kao and Li, "An Experiment with the Use of ChatGPT for LCSH Subject Assignment on Electronic Theses and Dissertations," *Cataloging & Classification Quarterly*, 2024 ([record](https://scholars.hkbu.edu.hk/en/publications/an-experiment-with-the-use-of-chatgpt-for-lcsh-subject-assignment/), [preprint](https://arxiv.org/abs/2403.16424)).
- Dobreski and Hastings, *Library Resources & Technical Services*, 2025 ([article](https://journals.ala.org/index.php/lrts/article/download/8440/11748)).
- "Large Language Models (LLMs) and Cataloging: Exploring How ChatGPT and Copilot Assign Subject Headings and Call Numbers," *NASKO* ([article](https://journals.lib.washington.edu/index.php/nasko/article/view/16375)).
- Library of Congress Labs, [Exploring Computational Description](https://labs.loc.gov/work/experiments/ECD).
- SemEval-2025 Task 5, [LLMs4Subjects](https://aclanthology.org/2025.semeval-1.328).
