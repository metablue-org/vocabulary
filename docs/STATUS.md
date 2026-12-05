# Status

What works today. Updated with every change a user would notice.

Last updated: 2026-12-04. Current phase: **Phase 1, Subject vocabularies complete** ([PLAN.md](PLAN.md)).

## Works now

- **LCSH, LCGFT, FAST and the LC Classification outline** in one SQLite file per dated snapshot, built from LC's bulk files at id.loc.gov (MADS/RDF), OCLC's FAST MARCXML files and the outline as text. The 2026-12-03 snapshot (LC files from that day, FAST from October 2024) is 1.9 GB and took 8 minutes 17 seconds to build on a laptop.
- **LCSH** has 268,367 main headings, 196,189 pre-combined headings (which list their parts in order), 3,804 subdivision records and 7,782 deleted headings. **LCGFT** has 2,681 terms and 193 deleted ones. Each heading keeps LC's notes, alternate and earlier forms, broader and related terms, class numbers (linked to the outline), geographic area code and pattern group.
- **Narrower terms** are worked out from broader links. LC's own narrower lists (305,480 links) were checked against them: 299 have no broader link the other way.
- **LC's generated place forms** (45,284, such as "Oregon--Trail Creek Watershed (Jackson County)") are stored as other forms of their place, so searching by either form finds it.
- **FAST headings find their LCSH source** in the same database.
- **Word search returns a shortlist for each vocabulary and category** ([ADR 0005](adr/0005-shortlists-per-vocabulary.md)): LCSH first, then LCGFT, then FAST, each result with its rank in its shortlist. Exact matches come first, then headings with every word of the phrase. A tool can ask for only the vocabularies its library uses (`vocabularies={"lcsh", "lcgft"}`, or `--vocabulary` on the command line).
- **Subdivision records** can be looked up, with LC's instructions for using them, but are never suggested as headings.
- **Source errors caught:** FAST headings marked deleted (161,288 in the October 2024 files) are kept with their replacements and never suggested. The 19 identifiers OCLC gave to two unrelated headings each are recorded, and neither heading is suggested.

## Not built yet

- Search that follows a deleted LCSH heading to its replacement (VOC #3).
- FAST headings derived from chosen LCSH headings, by rule (VOC #18).
- Generated descriptions and meaning-based search.

## Known limits

- A heading with every word of the phrase ranks above a closer match with fewer words. For "city planning maps", "City planning--Washington (D.C.)--Maps" comes before "City planning". The shortlist-recall measurement will show whether that costs anything.
- A typical search takes 0.15 to 0.25 seconds (the slowest of 50 tried took 0.8 seconds), but cold searches can take a few seconds.
- Search quality has only been checked by finding headings from their own labels (300 of 300). Real quality needs the shortlist-recall measurement.
