# 9. A tool should search twice; showing the model its results helps a little

Date: 2026-12-12
Status: Accepted

## Context

In a hand check of 40 misses on the recall test, half were the right idea in other words: a model wrote "Women saints" where LC chose "Women mystics". ADR 0008 answered part of this with meaning-based search. This record covers the other idea, from issue VOC #28: let the model see what its first search found, so it can pick the closer heading or search again with better wording.

This project has no model connection and no runtime dependencies (ADR 0003), so the test was split in two (VOC #40):
- this project wrote each first phrase's top 5 results, with LC's scope notes (`python -m metablue_vocab.results`);
- a tool with a model connection showed them to its model and saved what it picked and its new phrases;
- this project then scored those as a second group of phrases (`recall --sources`).

**The setup:**
- **Books and snapshot:** the same 200 books and the 2026-12-03 snapshot as every Phase 2 measurement.
- **Model:** the same small, low-cost model (Claude Haiku 5.5) for both rounds, so the test measures seeing the results, not a stronger model.
- **What the model sees:** the book's title page and summary, and the search results, fenced off as data.
- **How it picks:** by short ids such as "h3", so it can only choose headings it was shown. None of its 3,219 picks named anything else.
- **The control round:** the model sees its first phrases, but no results, and writes more. Without it, we couldn't tell whether seeing the results helps, or just asking twice.

**Results:** the share of LC's 615 headings in the top 5, with every phrase pooled (title, summary, the model's first phrases, plus any second round). A heading the model picked is searched by its own wording, so it always comes first.

| | Word search | Word and meaning search |
|---|---|---|
| First round only (today) | 368 (60%) | 411 (67%) |
| + control round: more phrases, no results shown | 418 (68%) | 460 (75%) |
| + round after seeing the results | **433 (70%)** | **470 (76%)** |
| Top 10 / top 20 after seeing the results | 74% / 79% | 80% / 84% |
| Top 5 with near misses after seeing the results | 78% | 83% |

**What each round cost**, for 200 books, from the model gateway's log:

| Round | Cost per book | Median time per book | Words the model reads, about |
|---|---|---|---|
| First round | $0.00015 | 1.3 s | 400 |
| Control round | $0.00022 | 1.6 s | 500 |
| After seeing word-search results | $0.00080 | 3.8 s | 3,000 |
| After seeing word and meaning results | $0.00087 | 4.0 s | 3,400 |

**What the model picked** after seeing word-search results:
- It picked 7.5 headings per book. 20% of them are LC's own, and 25% counting a heading one step broader or narrower.
- When LC's heading was among the results shown, the model picked it 84% of the time.
- The picks are a good shortlist, not final choices: LC assigns about 3 headings per book.

**A caution about the edge.** The round after seeing results searches more than the control round: its picks plus its new phrases, 3,330 searches against 1,998. Some of its 1 to 2 point edge may come from searching more, not from seeing the results.

## Options considered

| Option | For | Against |
|---|---|---|
| One round, as today | Simplest; one model call per book | Leaves 8 points on the table that a cheap second call recovers |
| A second round without showing results | Most of the gain (+8 points) for $0.0002 a book and under 2 seconds | The model can't see that a heading exists, so it can't choose one; every suggestion still comes only from search |
| A second round after showing results | The best recall (+10 points with word search, +9 with meaning search). The model picks real headings by id, so a tool has a shortlist of headings that exist, which it needs anyway | About 4 times the cost and twice the time of the control round, though still under a tenth of a cent and about 4 seconds a book. Its edge over the control round is small, and partly from searching more |
| Build the second round into this project | One place for the whole loop | Needs a model connection in a project with no runtime dependencies (ADR 0003), and repeats what a tool already has: its own model connection, privacy settings and cost tracking |

## Decision

A tool using this vocabulary should search in two rounds, and show its model the first round's results. This project doesn't build the loop itself: the tool has the model connection. How a tool should run it:

1. **First round:** the model writes short phrases from what it knows about the item, and the tool searches each one.
2. **Second round:** the tool shows the model each phrase's top results (`search()`, and `heading()` for scope notes), fenced off as data, each with a short id.
   - The model picks the headings that fit by id, and writes new phrases for what's missing. The tool searches those too.
   - The tool keeps only picks whose id it showed. That's what makes a pick a real heading.
3. **With meaning search on** (ADR 0008), the two rounds together found 76% of LC's headings in the top 5, the best of anything measured so far.
4. **The model's picks are a shortlist** for a person, or a later step, to choose from. They aren't final: about 1 in 4 is LC's heading or one step from it.

The control round shows that most of the gain comes from asking twice. A tool that must keep cost or time to a minimum can skip showing the results and lose 1 to 2 points.

## Consequences

- **Phase 2's VOC #28 is measured and decided.** The `results` command and `recall --sources` stay, so later changes to search can be checked the same way.
- **Only this project's own numbers are settled.** Whether a stronger model, more results per phrase, or showing broader and narrower headings would do better is untested. So is whether the edge over the control round holds up when both rounds search the same number of phrases.
- **The recall check is getting close to its limits.** It scores whether LC's heading is in reach, not whether a model would choose it. Choosing well from a shortlist of 7 or 8 picks is the next question, and it needs judging against what catalogers would accept.
- **The cost stays small at any scale a library would see:** about $1 for 1,000 books, for both rounds together, at this model's prices.
