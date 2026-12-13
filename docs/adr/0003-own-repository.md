# 3. The vocabulary database gets its own repository

Date: 2026-12-02
Status: Accepted

## Context

The vocabulary database was built inside the MetaBlue Cataloging Assistant (`metablue-org/cataloging-assistant`), as the `metablue_cataloging.vocab` package. By December 2026 it held FAST and the LC Classification outline, with LCSH and LCGFT next.

- **It stands alone.** Its code imports nothing from the rest of the assistant, only Python's standard library.
- **Others can use it.** Other MetaBlue tools, such as ones for selection and collection development, need the same headings and class numbers.
- **It works differently.** It's a data build with its own sources, licenses and snapshot dates, and it changes on a different schedule from the cataloging app.
- **It can be public now.** The Cataloging Assistant stays private until its first release; the vocabulary database has nothing private in it.

## Options considered

| Option | For | Against |
|---|---|---|
| Keep it inside the Cataloging Assistant | Nothing to set up | Other tools would have to depend on the whole assistant; it stays private |
| Two packages in one repository | One place to change both | Mixes two release schedules; the repo can't be public while the assistant isn't |
| Its own repository | Clear boundary; reusable; public now; its own plan and success criteria | Two repos to keep in step; changes that span both need two pull requests |

## Decision

1. The database moves to its own public repository, `metablue-org/vocabulary`, as the Python package `metablue_vocab`. It has no runtime dependencies.
2. **History starts fresh.** The code is copied as it stood on 2026-12-02. Its earlier history stays in the Cataloging Assistant's repository. Carrying the history over would need an extra tool (`git filter-repo`), and the earlier commits mostly concern the assistant.
3. **The Cataloging Assistant removes its copy.** When its harnesses start using the database, it adds `metablue-vocabulary` as a dependency, pinned to a tagged version from GitHub, and opens the database file from a path set in its configuration.
4. **The database file isn't shared.** Each user builds a snapshot from the source files, as before. Sharing a built file would mean distributing FAST data, which needs its license notice (see NOTICE).
5. **Model calls for generated descriptions are decided later.** The design in [ADR 0002](0002-local-vocabulary-database.md) has descriptions written through the assistant's model gateway. This repo can't depend on the assistant. When description work starts, a new ADR chooses between a small gateway here and a gateway package that MetaBlue projects share. [ADR 0010](0010-description-model-calls.md) chose a small script here.

## Consequences

- The vocabulary database has its own spec, plan and issues, on the shared MetaBlue board.
- The Cataloging Assistant's Phase 1 depends on this project's work (LCSH and LCGFT). The board shows that link.
- The design record moves here as ADR 0002. The assistant keeps its own copy as history, marked as moved.
- A change to the database's interface (its tables or its search results) needs a new version here and an update in the assistant.
