# Changelog

All notable changes are recorded here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- Moved from the MetaBlue Cataloging Assistant into its own repository (ADR 0003), as the `metablue_vocab` package with no runtime dependencies.
- FAST (all nine facets) and the LC Classification outline in one SQLite file per dated snapshot, with word search over headings and their "used for" forms. Deleted FAST headings are kept with what replaced them, and are never suggested.
- LCSH (with its subdivision records) and LCGFT, read from LC's bulk files at id.loc.gov (ADR 0004). Each heading keeps its notes, alternate and earlier forms, broader and related terms, class numbers, geographic area code and pattern group. Pre-combined headings list their parts in order. Deleted headings point to their replacements, including ones in LCGFT. Subdivision records can be looked up but are never suggested as headings. LC's generated place forms ("Oregon--Trail Creek Watershed (Jackson County)") find their place.
- FAST headings now find the LCSH headings they come from in the same database.
- Spec, plan, status and tech stack documents, and the MetaBlue handbook's checks on every commit and in CI.
