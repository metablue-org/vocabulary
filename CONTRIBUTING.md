# Contributing to MetaBlue Vocabulary

Thanks for your interest. The project is in early development and not yet accepting outside contributions. This page describes how contributions will work once it is.

## Who can help

- **Catalogers and metadata librarians:** tell us which vocabularies matter to you, and report headings that search finds badly. You don't need to write code.
- **Developers:** fix bugs, add tests, add vocabularies.

## Ground rules

This project follows the [MetaBlue handbook](https://github.com/metablue-org/handbook). In short:

1. **Open an issue first** for anything larger than a small fix.
2. **Small pull requests,** one change each, with tests.
3. **Plain-language summaries** that a non-developer can follow.
4. **Design changes need a decision record** in [`docs/adr/`](docs/adr/).
5. **No live calls in tests.** Tests use the small real records in `tests/fixtures/`.

## Development setup

```
uv sync
uv run pre-commit install          # run the checks on every commit
uv run pre-commit run --all-files  # run every check now
```

## AI coding assistants

Contributions made with AI coding assistants are welcome. The contributor is responsible for every line they submit. See [AGENTS.md](AGENTS.md) for the rules these assistants follow.

## License of contributions

The project is licensed under the [Apache License 2.0](LICENSE). By submitting a contribution, you agree it is licensed under the same terms (section 5 of the license).

## Code of conduct

Everyone taking part agrees to follow the [Code of Conduct](CODE_OF_CONDUCT.md).
