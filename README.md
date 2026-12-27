# MetaBlue Vocabulary

> **Early version (0.2.0): a promising start, with more work to do.** See [what works today](docs/STATUS.md).

A free copy of the subject vocabularies most US academic library catalogers use, searchable on your own computer:
- the Library of Congress Subject Headings (LCSH);
- LC Genre/Form Terms (LCGFT);
- the FAST subject headings;
- the outline of the LC Classification.

It's built so that an AI agent helping with cataloging can find and suggest subject headings that really exist.

## Why it matters

Libraries have tried asking AI chatbots to assign subject headings, and the results have disappointed. Published tests found headings that don't exist, headings too broad to be useful, and too little time saved to be worth it. Part of the problem is how the chatbot was asked: it had to recall hundreds of thousands of headings from memory, with nothing to check its answers against.

This project takes a different approach. The agent doesn't write headings from memory. It searches the real vocabularies and chooses from what it finds, and each choice can be checked against the published vocabulary. It's meant for anyone building a tool where an agent suggests subject headings for a cataloger to review. We're developing it further, and we'll shape it with feedback from working catalogers.

## What it can do today

- **Search all four vocabularies at once.** Type a short phrase, such as "urban planning" or "Ghosts -- Minnesota". You get the best-matching headings, 5 by default, in a separate list for each kind of heading: LCSH topics, LCSH places, LCGFT genre terms, FAST topics and so on. Separate lists mean a long run of topics can't push the places or genre terms out of view.
- **Show everything about one heading:**
  - whether it's still in use, or what replaced it;
  - what it covers, from the notes in its LCSH, LCGFT or FAST entry;
  - which broader, narrower and related headings it connects to;
  - which LC class numbers go with it.
- **Lead from an old heading to its replacement.** Searching a heading LC has since replaced finds the current one, marked as the replacement.
- **Find headings worded differently from your phrase (optional).** With meaning-based search turned on, "townscape" brings up "Streetscapes (Urban design)" and "Cities and towns", though neither uses that word. It's an add-on: it needs two more small programs and about 300 MB of prepared data, so it's off unless a tool asks for it. In our test on 200 books, it put LC's own headings in the top 5 more often: 67% instead of 60%.
- **Run on your own computer,** with no internet connection, account or paid AI service.

## What's in it, and what isn't

- **LCSH and LCGFT** come from the Library of Congress's free downloads at [id.loc.gov](https://id.loc.gov/download/). They're in the public domain in the United States.
- **FAST** here means only the FAST subject headings that OCLC publishes as open data under the [ODC Attribution License](https://opendatacommons.org/licenses/by/1-0/). This project doesn't use, contain or share WorldCat bibliographic records or any other OCLC data.
- **The LC Classification outline** has about 6,600 class ranges, converted from the outline LC publishes as PDFs. It's in the public domain in the United States, and a copy is included in this project.
- **Not included:** other schemes, such as Dewey, BISAC, MeSH and LC's Children's Subject Headings, and the LC Name Authority File.

The project doesn't share a ready-made database. Each person builds their own copy from files they download from the Library of Congress and from OCLC's FAST download page.

## How to use it

For now, setting it up takes some comfort with typing commands, or a colleague who has it. We plan to make it easier. The steps:

1. **Get this project's files.** At the top of this page, choose the green **Code** button, then **Download ZIP**, and unzip it. You don't need a GitHub account.
2. **Install uv,** a free program that sets up everything else this project needs. The [uv website](https://docs.astral.sh/uv/) has a one-line installer for Windows, Mac and Linux.
3. **Download the vocabulary files,** about 340 MB in all:
   - the LCSH and LCGFT files from [id.loc.gov/download](https://id.loc.gov/download/);
   - the FAST files from OCLC's FAST download page.

   You don't need to download the LC Classification outline: it's already in this project's files, in the `lcc` folder.
4. **Build your copy.** One command, typed in the project's folder, reads those files and builds a single 1.8 GB database file. It takes about 15 minutes on a laptop.
5. **Search it.** Type a command with a phrase, and the matching headings appear in the window.
6. **Optional: turn on meaning-based search.** One more command downloads a small AI model (about 30 MB, once) and prepares the headings in under a minute. After that, add `--meaning` to a search.
7. **Connect it to an AI agent.** Programmers can call it from their own tools. "For developers" below lists exactly what it offers.

## For developers

### Commands

Requires [uv](https://docs.astral.sh/uv/) and Python 3.12+. Nothing else: search uses SQLite's built-in full-text search.

The build reads files you download yourself:
- the FAST MARCXML zip files;
- LC's LCSH and LCGFT files (MADS/RDF as JSON-LD, from [id.loc.gov/download](https://id.loc.gov/download/)), kept in a folder named for the download date;
- the LC Classification outline, already in this project as `lcc/lcc-outline.txt` (one range per line). The build uses it unless `--lcc-outline` names another file.

```
uv sync
uv run python -m metablue_vocab.build --fast-dir <folder with FAST zips> --lc-dir <folder with LC files>
uv run python -m metablue_vocab.search data/vocab/<date>/vocab.sqlite "urban planning"
uv run python -m metablue_vocab.search data/vocab/<date>/vocab.sqlite "urban planning" --vocabulary lcsh --vocabulary lcgft
uv run python -m metablue_vocab.measure data/vocab/<date>/vocab.sqlite
uv run python -m metablue_vocab.recall data/vocab/<date>/vocab.sqlite recall-input.jsonl
```

Meaning-based search is an optional add-on ([ADR 0008](docs/adr/0008-meaning-search-add-on.md)). It needs numpy and the tokenizers library (`uv sync` installs them for development):

```
uv run python -m metablue_vocab.meaning data/vocab/<date>/vocab.sqlite
uv run python -m metablue_vocab.search data/vocab/<date>/vocab.sqlite "townscape" --meaning
```

The first command downloads the potion-base-8M model from Hugging Face once, pinned to one version and checked against known checksums. It saves the prepared numbers (0.29 GB for the 2026-12-03 snapshot) in a `meaning` folder next to the database. Run it again after building a new snapshot. `search`, `measure` and `recall` all take `--meaning`.

- **Snapshots.** Each snapshot is kept as built. Add `--replace` to rebuild one that already exists.
- **`measure`** checks a snapshot against the spec's targets. It searches 300 headings in each vocabulary by their own labels and times those searches. It also times 40 fixed topic phrases, on the first search after opening and again. Results are saved in a `measurements` folder next to the database.
- **`recall`** measures whether LC's own headings for real books turn up near the top of the results. It reads a file of test books: one JSON line per book, with LC's headings and the phrases to search with (the format is described in `metablue_vocab/recall.py`). Results are saved in the same folder. `--sources title,model` scores only those groups of phrases, and pools just them.
- **`results`** (`python -m metablue_vocab.results DATABASE INPUT OUT --source model`) writes each phrase's top 5 results in the lists the recall check scores, with each heading's scope note. It's for testing whether a model that sees these results can pick closer headings or search again (VOC #28). LC's own headings for the book are never written.

**Writing descriptions (tested; not used in search).** `descriptions/describe.py` writes short descriptions of LCSH and LCGFT headings with an AI model, through OpenRouter's batch service ([ADR 0010](docs/adr/0010-description-model-calls.md)). It isn't part of the installed package, needs nothing beyond Python, and costs money to run, so it shows an estimate first and stops if that's over the cap in `descriptions/settings.toml`. It needs an OpenRouter key in `OPENROUTER_API_KEY`.

```
uv run python -m descriptions.describe prepare data/vocab/<date>/vocab.sqlite headings.txt work
uv run python -m descriptions.describe submit work first
uv run python -m descriptions.describe fetch work first
```

`prepare` reads LC's notes, other wordings and links for each heading listed in `headings.txt`. Headings with none of these are marked "thin" and never sent. `fetch` saves the descriptions once the batch is done (usually within an hour, at most a day), and then deletes the batch from OpenRouter. The instructions the model gets are in `descriptions/prompt-describe-1.md`. `experiments/description_search.py` measures whether descriptions help search. On a sample of 56,455 headings they didn't help the top 5, so snapshots don't include them ([ADR 0011](docs/adr/0011-descriptions-stay-out-of-search.md)).

The design is in [ADR 0002](docs/adr/0002-local-vocabulary-database.md). How LC's files are read is in [ADR 0004](docs/adr/0004-reading-lcsh-and-lcgft.md).

### Installing it in your own tool

Install a fixed version from its tag:

```
uv add "metablue-vocabulary @ git+https://github.com/metablue-org/vocabulary@v0.2.0"
```

For meaning-based search, install the add-on too: `uv add "metablue-vocabulary[meaning] @ git+https://github.com/metablue-org/vocabulary@v0.2.0"`. It adds numpy and tokenizers. The package itself needs nothing beyond Python.

### What a tool calls

```python
from pathlib import Path

from metablue_vocab import VocabDatabase

with VocabDatabase(Path("data/vocab/2026-12-03/vocab.sqlite")) as vocab:
    for found in vocab.search("Ghosts -- Minnesota", vocabularies={"lcsh", "lcgft"}):
        print(found.vocabulary, found.category, found.rank, found.label, found.uri)
    detail = vocab.heading("http://id.loc.gov/authorities/subjects/sh85054821")
    matches = vocab.with_wording("Land use--Planning", "lcsh")
    notices = vocab.notices()
```

| Call | What it does | What comes back |
|---|---|---|
| `VocabDatabase(path, meaning=False)` | Opens a snapshot, read-only. Use it in a `with` block, or call `close()`. `meaning=True` adds meaning-based search ([ADR 0008](docs/adr/0008-meaning-search-add-on.md)), which holds about 1.15 GB in memory. | Raises `FileNotFoundError` if there's no file, and `ValueError` if the snapshot was built with a different layout (rebuild it). With `meaning=True`: `ImportError` if the add-on isn't installed, `FileNotFoundError` if the snapshot isn't prepared for it, and `ValueError` if it was prepared for a different snapshot. Each message says how to fix it. |
| `search(phrase, per_category=5, categories=None, vocabularies=None)` | Search for a short topic phrase ([ADR 0005](docs/adr/0005-shortlists-per-vocabulary.md)). With meaning search on, the LCSH topic and place lists, the LCGFT list and the FAST place list also take in headings close in meaning; exact and main-heading matches stay first. `categories` and `vocabularies` are sets that narrow it, such as `{"topical"}` or `{"lcsh", "lcgft"}`. | A list of `Candidate`: up to `per_category` results for each vocabulary and category, one list after another (LCSH, then LCGFT, then FAST). |
| `heading(uri)` | Everything stored about one heading, current or not. This is also how a tool checks a link before using it. | A dict (below), or `None` if the URI isn't in the vocabulary. |
| `with_wording(wording, vocabulary, lc_forms=False)` | Finds a heading by its exact wording, ignoring letter case and spacing. With `lc_forms`, a place also matches by how LC writes it. | A list of `(uri, how)` pairs. `how` is `"label"`, `"lc_form"` or `"replaced"` (the wording belongs to a deleted heading; the URI is what replaced it). |
| `notices()` | The license notices for the data in this snapshot, plus the model's when meaning search is on. A tool that shows or shares FAST headings must show them. | A list of strings. |
| `snapshot_date` | The snapshot's date. | A string such as `"2026-12-03"`. |

One `VocabDatabase` can be used for many searches; it remembers word counts while open. Open one per thread.

### A search result (`Candidate`)

| Field | Meaning |
|---|---|
| `uri` | The heading's identifier: id.loc.gov for LCSH and LCGFT, id.worldcat.org for FAST. |
| `vocabulary` | `"lcsh"`, `"lcgft"` or `"fast"`. |
| `category` | Which list it's in: `"topical"`, `"geographic"`, `"genre_form"`, `"chronological"`, `"event"`, `"personal"`, `"corporate"`, `"meeting"` or `"title"`. |
| `label` | The heading as the vocabulary writes it, such as `"Land use--Planning"`. |
| `rank` | Its place in its own list, from 1. Ranks aren't comparable across lists. |
| `matched_on` | Why it was suggested: `"exact"` (the phrase is its wording or an alternate form), `"main"` (the phrase's main heading, [ADR 0007](docs/adr/0007-main-heading-of-a-phrase.md)), `"replaced"` (the phrase is a deleted heading's wording), `"label"` or `"variant"` (words matched its label or an alternate form), or `"meaning"` (close in meaning to the phrase, found only by meaning search). |
| `matched_text` | The wording that matched, for showing a cataloger why. For `"meaning"`, the heading's wording or "used for" wording closest in meaning. |
| `score` | The score used to order results inside a list: word matches, plus meaning matches when meaning search is on. Not meaningful on its own. |
| `usage_wc` | The usage count given in the FAST files for the heading. FAST only; `None` for LCSH and LCGFT. |

Search never suggests deleted headings, subdivision records or headings whose identifier the source gave to two different headings.

### A heading's details (`heading(uri)`)

| Key | Meaning |
|---|---|
| `uri`, `local_id`, `vocabulary`, `category`, `label`, `marc_tag` | Who the heading is. `marc_tag` is the heading's field in the authority data (150, 151, 155 and so on). |
| `status` | `"current"`, `"deleted"` or `"conflict"`. Only a current heading may be used in a record. |
| `form` | `"simple"`, `"precombined"` (a heading with subdivisions, whose parts are listed as `component` relations) or `"subdivision"` (only ever follows another heading). |
| `usage_wc`, `usage_lc`, `coordinates` | Usage counts and a place's coordinates, as given in the FAST files; `None` elsewhere. |
| `variants` | Other wordings: `label`, `kind` (`used_for`, `lc_form`, `earlier_form` or `geographic_subdivision`) and `uri`. |
| `relations` | `kind` (`broader`, `related`, `component`, `replaced_by`, `earlier` or `later`), `target_uri`, `target_label`, `target_status` (`None` if the target isn't in the vocabulary) and `position` (for components). |
| `narrower` | Current headings that list this one as broader: `uri` and `label`. |
| `notes` | `marc_tag` and `text` of the notes in the heading's LCSH, LCGFT or FAST entry, such as scope notes. |
| `class_numbers` | `start`, `end`, `caption`, and where they fall in the LC Classification outline: `outline_code` and `outline_path`. |
| `lc_links` | For FAST headings, the LC heading they come from: `vocabulary`, `lc_id`, `uri`, `label`, `marc_tag`. |
| `external_links` | Links to other sources given in the vocabulary data (Wikidata, VIAF, GeoNames and others): `source`, `url`, `label`, `relation`. |
| `codes` | LC's geographic area code (`gac`) and pattern group (`lc_pattern`). |
| `conflicts` | When `status` is `"conflict"`, the other heading the source gave the same identifier. |

Keys not listed here (`id`, `label_key`, `source_id`) are internal.

### What "stable" means

- **The interface.** The calls, fields and keys above are the package's interface. It follows [Semantic Versioning](https://semver.org/).
- **Versions.** While the version starts with 0, a minor version (0.2.0) may change the interface, and the [changelog](CHANGELOG.md) says how. A patch version (0.1.1) never does.
- **The database layout** has its own number (`SCHEMA_VERSION`, now 4). A new layout means rebuilding snapshots, and it always comes with a new minor version.
- **Everything else** in the package, including the module layout and the command-line output, may change at any time.

### Checks

```
uv run pre-commit install          # checks run on every commit
uv run pre-commit run --all-files  # run every check now
```

## How it's built

This project follows the [MetaBlue handbook](https://github.com/metablue-org/handbook).

- [Spec](docs/SPEC.md): what it's for and how we measure it
- [Plan](docs/PLAN.md): phases and how we know each is done
- [Status](docs/STATUS.md): what works today
- [Tech stack](docs/TECH_STACK.md)
- [Decision records](docs/adr/)
- [Delivery briefs](docs/briefs/): plain-language summaries of each phase
- [Changelog](CHANGELOG.md)

## Data licenses

This project contains information from [FAST (Faceted Application of Subject Terminology) Data](https://www.oclc.org/research/areas/data-science/fast/download.html), which is made available by OCLC Online Computer Library Center, Inc. under the [ODC Attribution License](https://opendatacommons.org/licenses/by/1-0/). Anyone who shares a database built from it must include that notice. Library of Congress vocabularies (LCSH, LCGFT and the LC Classification outline) are in the public domain in the United States. See [NOTICE](NOTICE).

MetaBlue is an independent project. It isn't affiliated with, sponsored by or endorsed by OCLC or the Library of Congress. FAST and WorldCat are OCLC's names, used here only to say what we mean.

## License

The code is under the [Apache License 2.0](LICENSE).
