# Status

What works today. Updated with every change a user would notice.

Last updated: 2026-12-02. Current phase: **Phase 1, Subject vocabularies complete** ([PLAN.md](PLAN.md)).

## Works now

- **FAST and the LC Classification outline** in one SQLite file per dated snapshot, built from OCLC's FAST MARCXML files and the outline as text. A full build is 1.5 GB and takes about 13 minutes on a laptop.
- **Word search** over headings and their "used for" forms, returning the best few per category.
- **Source errors caught:** FAST headings marked deleted (161,288 in the October 2024 files) are kept with their replacements and never suggested. The 19 identifiers OCLC gave to two unrelated headings each are recorded, and neither heading is suggested.

## Not built yet

- LCSH and LCGFT.
- Generated descriptions and meaning-based search.

## Known limits

- A typical search takes 0.1 to 0.2 seconds, but broad or cold searches can take a few seconds.
- Search quality has only been checked by finding headings from their own labels (300 of 300). Real quality needs the shortlist-recall measurement.
