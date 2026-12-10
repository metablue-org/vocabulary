# 8. Meaning-based search is an optional add-on, using a light model

Date: 2026-12-09
Status: Proposed

## Context

Word search finds a heading only when the phrase shares its words. In a hand check of 40 misses on the recall test, half were the right idea in other words: "Wealth" for LC's "Rich people". ADR 0002 planned meaning-based search as a separate, rebuildable layer, added only if it beats word search. This record covers issue VOC #34.

**It does beat word search.** VOC #12 (PR #33) tested it on the same 200 books and snapshot. A small AI model, run on the computer at no cost, turns each heading and each phrase into a list of numbers that captures its meaning. Search then finds the headings whose numbers are closest to the phrase's. Combining word and meaning search raised the share of LC's headings in the top 5 from 60% to 67 or 68%, depending on the model.

**The catch is the package's promise.** The package uses only Python's standard library, so any tool can use it (ADR 0003). Meaning search needs extra software and a model, and the test used about 500 MB of it. This record settles:
- which model;
- how it runs;
- how a tool turns it on;
- where the prepared numbers live;
- what it costs in speed, memory and disk.

**What was measured** (VOC #34, all on this laptop with nothing else running, on the 2026-12-03 snapshot). The scope is LCSH topics and places, LCGFT genre terms and FAST places: 612,000 headings and 507,000 "used for" wordings. Names are left out, as ADR 0002 says.

| Setup | LC headings in top 5 (of 615) | Top 10 | Top 20 | Top 5 with near misses | Prepared numbers on disk |
|---|---|---|---|---|---|
| Word search (today) | 368 (60%) | 63% | 69% | 68% | none |
| Light model (potion-base-8M), full size | 411 (67%) | 71% | 75% | 74% | 1.15 GB |
| Light model, compact | 411 (67%) | 71% | 75% | 74% | **0.29 GB** |
| Light model, compact, headings' own wordings only | 407 (66%) | 70% | 74% | 73% | 0.16 GB |
| bge-small, full size | 416 (68%) | 72% | 78% | 74% | 1.72 GB |
| bge-small, compact | 415 (67%) | 72% | 78% | 74% | 0.43 GB |
| bge-small, compact, own wordings only | 413 (67%) | 73% | 78% | 74% | 0.24 GB |

How to read the table:
- **"Compact"** stores each number in one byte instead of four. It changed the top-5 count by one heading at most.
- **"Own wordings only"** leaves out the "used for" wordings. It lost 3 to 4 headings.
- **The 0.16 and 0.24 GB figures** are worked out, not saved: "own wordings only" was tested at full size, and compact storage keeps a quarter of the space.

The other costs:

| | Light model | bge-small (PyTorch) | bge-small (ONNX Runtime) |
|---|---|---|---|
| Software beyond numpy | the small model2vec library, about 30 MB with the model | about 500 MB | about 50 MB, plus a 133 MB model file |
| Time to prepare all 1.1 million wordings | under 2 seconds | about 53 minutes | about 53 minutes |
| Searches under 0.5 seconds, word and meaning combined (300 phrases) | 95.0% (median 0.17 s) | 95.7% (median 0.21 s, tested 2026-12-08) | 93.3% (median 0.20 s) |
| Same phrases, word search alone, same run | 96.7% | 98.7% | 97.7% |
| License | MIT | MIT | MIT |

Other findings:
- **ONNX Runtime and PyTorch give identical numbers for bge-small.** On 20,000 sampled wordings, the lowest similarity between the two was 1.000000. ONNX Runtime is just much smaller to install.
- **The speed target is tight either way.** The slowest searches are slow in word search too (1.3 seconds at worst, alone), and meaning search adds 0.05 to 0.1 seconds.
- **Memory.** Comparing a phrase with 600,000 wordings takes 20 to 30 milliseconds when the numbers are held at full size in memory. Holding them compact makes it about 10 times slower. So compact storage saves disk space but not memory: an open database with meaning search uses about 1.15 GB more memory with the light model.
- **Licenses.** Both models' cards were read on 2026-12-09:
  - [potion-base-8M](https://huggingface.co/minishlab/potion-base-8M): MIT.
  - [bge-small-en-v1.5](https://huggingface.co/BAAI/bge-small-en-v1.5): MIT; "can be used for commercial purposes free of charge".

## Options considered

**Which model**

| Option | For | Against |
|---|---|---|
| **A. The light model (potion-base-8M)** | Within 1 point of bge-small in the top 5 (411 against 416 headings). Prepares the numbers in 2 seconds, so every user can build them in step with their snapshot. Smallest software. Fastest searches | 3 points behind bge-small in the top 20 (75% against 78%). Weaker on meaning alone (62% against 65%), so it leans more on word search |
| B. bge-small on ONNX Runtime | The best scores, especially further down the list | About an hour to prepare on a laptop, for every snapshot. 180 MB to download. Missed the speed target in this run (93.3%) |
| C. bge-small on PyTorch | Same scores as B | 500 MB of software; no gain over B |

**How a tool gets it**

| Option | For | Against |
|---|---|---|
| **D. An optional add-on, `metablue-vocabulary[meaning]`, that a tool turns on when opening a database** | The package itself keeps no dependencies. Tools that don't want it see no change | Two ways to search; tests must cover both |
| E. Make it a normal dependency | One way to search | Breaks the promise every tool relies on (ADR 0003) |
| F. Leave it as an experiment | No work | Gives up 7 points in the top 5 |

**Where the prepared numbers live**

| Option | For | Against |
|---|---|---|
| **G. A separate folder next to the snapshot, named for the model, stored compact** | Matches ADR 0002. Can be deleted and rebuilt without touching the database. 0.29 GB | One more thing to build after a snapshot |
| H. Inside the SQLite database | One file | Grows every database, even for tools that don't use meaning search; must be rebuilt with it |

## Decision

**Offer meaning-based search as an optional add-on, using the light model (potion-base-8M), with its prepared numbers stored compactly in a separate folder next to each snapshot.** Options A, D and G.

1. **The package itself doesn't change for tools that don't ask.** Installing `metablue-vocabulary` alone still needs nothing beyond Python. Installing `metablue-vocabulary[meaning]` adds numpy and what the light model needs. The aim is the smallest set: numpy and the tokenizers library. We'll reproduce the model's simple method and check it in tests against the model's own library, and fall back on that library if the results don't match exactly.
2. **A tool turns it on.** It opens a database with meaning search switched on. If the add-on or the prepared numbers are missing, it gets a clear error saying how to fix it, instead of a quiet fall back to word search. Search stays word-only unless a tool asks.
3. **How results are ordered** is what the test measured.
   - Inside each shortlist the layer covers, exact and main-heading matches from word search stay first (ADR 0007).
   - The rest are ordered by combining their places in the word and meaning lists (reciprocal rank fusion, as word search already uses).
   - A heading found only by meaning is marked `matched_on` "meaning", so a tool can show the cataloger why it was suggested.
   - Shortlists outside the layer (names, FAST topics and others) are word search's, unchanged.
4. **Scope:** LCSH topics and places, LCGFT genre terms and FAST places, each heading's own wording and its "used for" wordings. Never names (ADR 0002). Adding FAST topics is a later choice, since the recall check doesn't score them.
5. **Preparing the numbers** is one command, run after building a snapshot. It downloads the model once (about 30 MB, from the model's page on Hugging Face) and pins it to one exact version, so results don't change unnoticed. After that it runs offline. The folder records the model, its version and the snapshot date, and search refuses a folder that doesn't match its database.
6. **Licenses.** The model's MIT notice is added to NOTICE and to `notices()` when meaning search is on.
7. **The interface grows, but nothing breaks.** Opening a database and the new `matched_on` value are additions, recorded in the README and CHANGELOG. Under the 0.x rules that's a minor version (0.2.0).

## Consequences

- **Recall rises** from 60% to 67% in the top 5 for tools that turn it on (74% counting near misses), on the 200-book test.
- **The gain over bge-small is kept small on purpose.** The folder is named for its model, so bge-small on ONNX Runtime can be added later as a second choice if tools want the extra 3 points in the top 20 and can wait an hour per snapshot.
- **Speed needs watching.** Combined search met the 0.5-second target on exactly 95.0% of phrases in this run. Most of the slowest searches are slow in word search already. If it slips below the target, the first steps are to run the word and meaning searches at the same time, and to look at word search's slowest phrases.
- **Memory.** An open database with meaning search holds about 1.15 GB more in memory. That's fine on a laptop with 8 GB or more, but it's worth saying in the README.
- **It doesn't fix every "other words" miss.** "Women mystics" still isn't found from "Women saints", because "Women saints" is itself a heading and stays on top. Letting the agent see results and search again (VOC #28) is measured next, against this setup.
- **Building it** is its own issue, with tests that use a tiny saved model, so they make no live calls and don't download anything.
