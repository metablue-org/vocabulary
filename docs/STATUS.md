# Status

What works today. Updated with every change a user would notice.

Last updated: 2026-12-03. Current phase: **Phase 1, Subject vocabularies complete** ([PLAN.md](PLAN.md)).

## Works now

- **LCSH, LCGFT, FAST and the LC Classification outline** in one SQLite file per dated snapshot, built from LC's bulk files at id.loc.gov (MADS/RDF), OCLC's FAST MARCXML files and the outline as text. The 2026-12-03 snapshot (LC files from that day, FAST from October 2024) is 1.9 GB and took 8 minutes 17 seconds to build on a laptop.
- **LCSH** has 268,367 main headings, 196,189 pre-combined headings (which list their parts in order), 3,804 subdivision records and 7,782 deleted headings. **LCGFT** has 2,681 terms and 193 deleted ones. Each heading keeps LC's notes, alternate and earlier forms, broader and related terms, class numbers (linked to the outline), geographic area code and pattern group.
- **Narrower terms** are worked out from broader links. LC's own narrower lists (305,480 links) were checked against them: 299 have no broader link the other way.
- **LC's generated place forms** (45,284, such as "Oregon--Trail Creek Watershed (Jackson County)") are stored as other forms of their place, so searching by either form finds it.
- **FAST headings find their LCSH source** in the same database.
- **Word search** over headings and their alternate forms, returning the best few per vocabulary and category.
- **Subdivision records** can be looked up, with LC's instructions for using them, but are never suggested as headings.
- **Source errors caught:** FAST headings marked deleted (161,288 in the October 2024 files) are kept with their replacements and never suggested. The 19 identifiers OCLC gave to two unrelated headings each are recorded, and neither heading is suggested.

## Not built yet

- Search that follows a deleted LCSH heading to its replacement (VOC #3).
- Ranking across vocabularies (VOC #4).
- Generated descriptions and meaning-based search.

## Known limits

- Results come grouped by vocabulary and category, best few in each, with exact matches first inside a group. The groups are in alphabetical order, so an exact LCSH match can come after loose FAST matches. VOC #4 ranks across groups.
- A typical search takes 0.1 to 0.4 seconds, but broad or cold searches can take a few seconds.
- Search quality has only been checked by finding headings from their own labels (300 of 300). Real quality needs the shortlist-recall measurement.
