# Changelog

All notable changes are recorded here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- Moved from the MetaBlue Cataloging Assistant into its own repository (ADR 0003), as the `metablue_vocab` package with no runtime dependencies.
- FAST (all nine facets) and the LC Classification outline in one SQLite file per dated snapshot, with word search over headings and their "used for" forms. Deleted FAST headings are kept with what replaced them, and are never suggested.
- Spec, plan, status and tech stack documents, and the MetaBlue handbook's checks on every commit and in CI.
