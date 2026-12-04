# Rules for AI coding agents in this repo

These rules apply to any coding agent (Claude Code, Codex and others) and to the humans directing them.

This project follows the [MetaBlue handbook](https://github.com/metablue-org/handbook): its process (spec, plan, issues, build, evaluate, deliver), controls and standards. The rules below add what is specific to this project.

## Project documents

- [docs/SPEC.md](docs/SPEC.md): what we're building and for whom.
- [docs/PLAN.md](docs/PLAN.md): phases with success criteria. Tick a criterion only when it is verified.
- [docs/STATUS.md](docs/STATUS.md): what works today. Update it with every change a user would notice.
- [docs/TECH_STACK.md](docs/TECH_STACK.md): the tools we build with.
- [docs/adr/](docs/adr/) and [docs/briefs/](docs/briefs/): decisions and delivery briefs.
- Work is tracked as GitHub issues on the MetaBlue project board. Issue titles start with `[VOC]`, this project's code. Every pull request closes an issue.

## How we work

1. **Trade-offs before code.** Before a non-trivial change, explain the options and why you picked one, in plain language.
2. **Plan, then wait.** When asked to plan, write or update `docs/PLAN.md` with phases and checkable success criteria, then stop for the owner's approval.
3. **Small slices.** One issue, one branch, one pull request, with tests: `feat/<name>`, `fix/<name>`, `docs/<name>`, `chore/<name>`.
4. **Decision records.** Any change to the database layout, the sources or the search method gets an ADR in `docs/adr/`.
5. **Plain-language summaries.** Commits and pull requests say what changed and why it matters to catalogers.
6. **Tests without live calls.** Tests use the small real records in `tests/fixtures/` and never call id.loc.gov or any other live service.
7. **Checks pass before commit:** `uv run pre-commit run --all-files`. Never skip them with `--no-verify`, and never lower a threshold, add an ignore or exclude a file to get green.
8. **Merge only when asked.** Open the pull request; the owner reviews it. Merge only when the owner asks you to merge that pull request, and only once its checks are green.

## Design rules for the product

- **No runtime dependencies.** The package uses Python's standard library only, so any tool can use it. Adding one needs an ADR and the owner's OK.
- **Real headings only.** Every identifier in the database comes from a source file. Deleted headings and identifiers shared by unrelated headings are stored but never returned as suggestions.
- **Read the original files.** Builds read OCLC's and LC's own files and record each source's file name, URL, date, checksum and license.
- **Snapshots don't change.** A build never overwrites an existing snapshot unless asked (`--replace`), because measurements point to a snapshot by its date.
- **Read-only at use.** Tools open the database read-only.
- **Generated text is labeled.** Any model-written description is stored with its model, prompt version and date, is marked as generated, and is never treated as evidence.
- **Attribution travels.** FAST data carries OCLC's ODC-By notice wherever it's shared (see NOTICE).
- **Ask before big downloads** (over 200 MB) and before any paid model run over $1.

## Never commit

`.env`, API keys or tokens, `data/` (source downloads and built snapshots), or `CLAUDE.local.md`.
