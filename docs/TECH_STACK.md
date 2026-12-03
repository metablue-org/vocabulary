# Tech stack

The tools the plan relies on. Changing one of these needs a decision record in [docs/adr/](adr/).

Last reviewed: 2026-12-02.

| Part | Tool | Why | Record |
|---|---|---|---|
| Language | Python 3.12, standard library only | No dependencies for tools that use it | [ADR 0003](adr/0003-own-repository.md) |
| Packages and environments | uv | One lock file for every machine | |
| Database | SQLite with its built-in full-text search (FTS5) | Comes with Python; one file per snapshot; many readers at once | [ADR 0002](adr/0002-local-vocabulary-database.md) |
| Sources | OCLC FAST MARCXML; id.loc.gov bulk files (LCSH, LCGFT); LCC outline as text | The original files, so every row's origin is recorded | [ADR 0002](adr/0002-local-vocabulary-database.md) |
| Tests | pytest with pytest-cov (80% floor), using a few real records as fixtures | Never calls a live service | |
| Checks | pre-commit running ruff, mypy (strict), detect-secrets and pytest; pip-audit in CI | Same checks locally and in CI | [Handbook CONTROLS](https://github.com/metablue-org/handbook/blob/main/CONTROLS.md) |
| CI | GitHub Actions | | |
