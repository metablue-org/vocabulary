import io
import shutil
import sqlite3
import zipfile
from collections.abc import Iterator
from pathlib import Path

import pytest

from metablue_vocab import build, search
from metablue_vocab.lcc import Outline, parse_outline
from metablue_vocab.model import Heading
from metablue_vocab.schema import TABLES
from metablue_vocab.search import VocabDatabase, shortlist_order
from metablue_vocab.search import main as search_main
from metablue_vocab.text import heading_parts, narrowed_query, word_runs

FIXTURES = Path(__file__).parent / "fixtures"
CITY_PLANNING = "http://id.worldcat.org/fast/862177"
ROCK_MUSIC = "http://id.worldcat.org/fast/1099204"
POPULAR_MUSIC = "http://id.worldcat.org/fast/1071422"
DELETED = "http://id.worldcat.org/fast/793679"
CITY_PLANNING_BROADER = "(OCoLC)fst01065224</subfield>"
ROCK_MUSIC_BROADER = '<subfield code="0">(OCoLC)fst01071422</subfield>'


@pytest.fixture(scope="module")
def database(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return build.build(
        build.find_fast_files(FIXTURES),
        FIXTURES / "lcc-outline.txt",
        tmp_path_factory.mktemp("vocab") / "vocab.sqlite",
        "2026-01-01",
        log=io.StringIO(),
        lc_files=build.find_lc_files(FIXTURES),
    )


@pytest.fixture
def vocab(database: Path) -> Iterator[VocabDatabase]:
    opened = VocabDatabase(database)
    yield opened
    opened.close()


def test_an_alternate_form_finds_the_heading_exactly(vocab: VocabDatabase) -> None:
    hits = vocab.search("Urban Planning", categories={"topical"})
    first = {c.vocabulary: c for c in hits if c.rank == 1}

    assert first["fast"].uri == CITY_PLANNING
    assert first["lcsh"].uri == "http://id.loc.gov/authorities/subjects/sh85026282"
    for found in first.values():
        assert (found.matched_on, found.matched_text) == ("exact", "Urban planning")


def test_a_place_is_found_by_the_name_form_lc_uses(vocab: VocabDatabase) -> None:
    hits = vocab.search("Santa Cruz (Calif.)", categories={"geographic"})

    assert (hits[0].label, hits[0].matched_on) == ("California--Santa Cruz", "exact")
    assert hits[0].matched_text == "Santa Cruz (Calif.)"


def test_a_region_does_not_borrow_the_citys_lc_name(tmp_path: Path) -> None:
    # FAST links "Santa Cruz Region" to the city's LC name too.
    source = tmp_path / "source"
    source.mkdir()
    city = (FIXTURES / "FASTGeographic.marcxml").read_text(encoding="utf-8")
    region = city.replace(
        '<subfield code="z">Santa Cruz</subfield>',
        '<subfield code="z">Santa Cruz Region</subfield>',
    )
    assert region != city
    (source / "FASTGeographic.marcxml").write_text(region, encoding="utf-8")
    path = build.build(
        build.find_fast_files(source),
        FIXTURES / "lcc-outline.txt",
        tmp_path / "vocab.sqlite",
        "2026-01-01",
        log=io.StringIO(),
    )

    vocab = VocabDatabase(path)
    try:
        assert [c.matched_on for c in vocab.search("Santa Cruz (Calif.)")] == ["label"]
    finally:
        vocab.close()


def test_word_search_ignores_order_and_endings(vocab: VocabDatabase) -> None:
    assert CITY_PLANNING in [c.uri for c in vocab.search("planning cities")]


def test_word_search_ignores_accents(vocab: VocabDatabase) -> None:
    hits = vocab.search("Ju wasi")

    # FAST and LCSH both give this alternate form, and each vocabulary gets its own places.
    assert {(c.vocabulary, c.label, c.matched_on) for c in hits} == {
        ("fast", "!Kung (African people)", "variant"),
        ("lcsh", "!Kung (African people)", "variant"),
    }


def test_results_are_the_best_few_in_each_category(vocab: VocabDatabase) -> None:
    hits = vocab.search("California planning", per_category=1)

    groups = [(c.vocabulary, c.category) for c in hits]
    assert len(groups) == len(set(groups))
    assert sorted(c.category for c in hits if c.vocabulary == "fast") == ["geographic", "topical"]
    only_places = vocab.search("California planning", categories={"geographic"})
    assert [c.label for c in only_places] == ["California--Santa Cruz"]


def test_a_place_and_a_genre_term_reach_their_shortlists_alongside_topics(
    vocab: VocabDatabase,
) -> None:
    hits = vocab.search("city planning maps Santa Cruz", per_category=1)

    best = {(c.vocabulary, c.category): c.label for c in hits}
    assert best[("lcsh", "topical")] == "City planning"
    assert best[("fast", "topical")] == "City planning"
    assert best[("lcgft", "genre_form")] == "Maps"
    assert best[("fast", "geographic")] == "California--Santa Cruz"


def test_shortlists_come_in_a_fixed_order_with_a_rank_in_each(vocab: VocabDatabase) -> None:
    hits = vocab.search("city planning maps Santa Cruz")

    order = [shortlist_order(c.vocabulary, c.category) for c in hits]
    assert order == sorted(order)
    assert [c.vocabulary for c in hits].index("lcgft") < [c.vocabulary for c in hits].index("fast")
    ranks: dict[tuple[str, str], list[int]] = {}
    for c in hits:
        ranks.setdefault((c.vocabulary, c.category), []).append(c.rank)
    assert all(found == list(range(1, len(found) + 1)) for found in ranks.values())


def test_a_vocabulary_or_category_not_listed_comes_last() -> None:
    assert shortlist_order("mesh", "topical") > shortlist_order("fast", "title")
    assert shortlist_order("lcsh", "occupation") > shortlist_order("lcsh", "title")


def test_search_can_be_limited_to_some_vocabularies(vocab: VocabDatabase) -> None:
    hits = vocab.search("city planning maps", vocabularies={"lcsh", "lcgft"})

    assert {c.vocabulary for c in hits} == {"lcsh", "lcgft"}


def test_headings_with_every_word_come_before_partial_matches(
    database: Path, tmp_path: Path
) -> None:
    copy = tmp_path / "vocab.sqlite"
    shutil.copy(database, copy)
    db = sqlite3.connect(copy)
    ids = {}
    for n, label in enumerate(["Planning", "Notes on planning for growing towns and cities"]):
        cursor = db.execute(
            "INSERT INTO headings (uri, local_id, vocabulary, category, marc_tag, label, "
            "label_key, status, source_id) VALUES (?, ?, 'lcsh', 'topical', '150', ?, ?, "
            "'current', 1)",
            (f"http://id.loc.gov/authorities/subjects/shx{n}", f"shx{n}", label, label.casefold()),
        )
        db.execute(
            "INSERT INTO heading_fts (rowid, label) VALUES (?, ?)", (cursor.lastrowid, label)
        )
        ids[label] = cursor.lastrowid
    # The partial match also matches on an alternate form, so it is found in both
    # indexes and its combined rank beats the full match, found in one.
    cursor = db.execute(
        "INSERT INTO variants (heading_id, label, label_key, kind) "
        "VALUES (?, 'Planning, Civic', 'planning, civic', 'used_for')",
        (ids["Planning"],),
    )
    db.execute(
        "INSERT INTO variant_fts (rowid, label) VALUES (?, 'Planning, Civic')", (cursor.lastrowid,)
    )
    db.commit()
    db.close()

    vocab = VocabDatabase(copy)
    try:
        lcsh = [c.label for c in vocab.search("planning cities") if c.vocabulary == "lcsh"]
    finally:
        vocab.close()
    assert lcsh.index("Notes on planning for growing towns and cities") < lcsh.index("Planning")
    assert lcsh.index("City planning") < lcsh.index("Planning")


# In the test database, "planning" is in 6 headings and "music" in 5. With the line at 4,
# both count as common words (ADR 0006). Every shortlist in the test database is small,
# so these tests treat none as small unless they say so.
@pytest.fixture
def common_line(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(search, "_COMMON_WORD", 4)
    monkeypatch.setattr(search, "_SMALL_SHORTLIST", 0)


@pytest.mark.usefixtures("common_line")
def test_a_heading_linked_only_by_a_common_word_is_skipped(vocab: VocabDatabase) -> None:
    labels = {c.label for c in vocab.search("rock music")}

    assert "Rock music" in labels
    assert "Popular music" not in labels
    assert "Luthéal music" not in labels


def test_without_common_words_nothing_is_skipped(vocab: VocabDatabase) -> None:
    labels = {c.label for c in vocab.search("rock music")}

    assert {"Rock music", "Popular music", "Luthéal music"} <= labels


@pytest.mark.usefixtures("common_line")
def test_a_common_word_alongside_another_word_of_the_phrase_is_kept(
    vocab: VocabDatabase,
) -> None:
    found = {c.label: c for c in vocab.search("land use planning", vocabularies={"lcsh"})}

    assert "Land use--Planning" in found
    # Another word on an alternate form counts too: "Land use, Urban--Planning".
    assert found["City planning"].matched_text == "Land use, Urban--Planning"


@pytest.mark.usefixtures("common_line")
def test_a_one_word_phrase_is_not_narrowed(vocab: VocabDatabase) -> None:
    labels = {c.label for c in vocab.search("music")}

    assert {"Rock music", "Popular music", "Luthéal music"} <= labels


@pytest.mark.usefixtures("common_line")
def test_a_heading_whose_wording_is_part_of_the_phrase_is_always_kept(
    vocab: VocabDatabase, monkeypatch: pytest.MonkeyPatch
) -> None:
    kept = [c for c in vocab.search("regional planning") if c.label == "Planning"]

    assert {c.vocabulary for c in kept} == {"fast", "lcsh"}
    assert all(c.matched_on != "exact" for c in kept)
    # Without the exact-wording lookup, "planning" is its only link and it is skipped.
    monkeypatch.setattr(search, "_LONGEST_RUN", 0)
    assert "Planning" not in {c.label for c in vocab.search("regional planning")}


@pytest.mark.usefixtures("common_line")
def test_a_small_shortlist_is_never_narrowed(
    database: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def search_road_maps() -> set[tuple[str, str, str]]:
        opened = VocabDatabase(database)
        try:
            return {(c.vocabulary, c.category, c.label) for c in opened.search("road maps")}
        finally:
            opened.close()

    # "maps" is in 2 headings, so common with the line at 1. "road" is in none.
    monkeypatch.setattr(search, "_COMMON_WORD", 1)
    assert ("lcgft", "genre_form", "Gravity anomaly maps") not in search_road_maps()

    # LCGFT has 5 headings in the test database (one deleted), so with a line of 6 it is
    # small. FAST topical, with 7, is not.
    monkeypatch.setattr(search, "_SMALL_SHORTLIST", 6)
    assert ("lcgft", "genre_form", "Gravity anomaly maps") in search_road_maps()
    # A big shortlist is still narrowed: "music" is common with the line at 4.
    monkeypatch.setattr(search, "_COMMON_WORD", 4)
    opened = VocabDatabase(database)
    try:
        fast = {c.label for c in opened.search("rock music") if c.vocabulary == "fast"}
    finally:
        opened.close()
    assert "Rock music" in fast
    assert "Popular music" not in fast


@pytest.mark.usefixtures("common_line")
def test_word_counts_are_forgotten_after_a_while(
    vocab: VocabDatabase, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(search, "_COUNTS_REMEMBERED", 2)
    for phrase in ["rock music", "land use planning", "rock music"]:
        labels = {c.label for c in vocab.search(phrase)}

    assert "Rock music" in labels
    assert "Popular music" not in labels


def test_a_narrowed_query_needs_another_word_beside_a_common_one() -> None:
    assert narrowed_query(["rock", "music"], {"music"}) == '"rock" OR ("music" AND ("rock"))'
    assert narrowed_query(["United", "States"], {"United", "States"}) == (
        '("United" AND ("States")) OR ("States" AND ("United"))'
    )
    assert narrowed_query(["music"], {"music"}) == '"music"'
    assert narrowed_query(["rock", "music"], set()) == '"rock" OR "music"'


def test_word_runs_are_every_stretch_of_the_phrase_up_to_a_length() -> None:
    assert word_runs("Law and Legislation", 2) == {
        "law",
        "and",
        "legislation",
        "law and",
        "and legislation",
    }
    assert "law and legislation" in word_runs("Law and Legislation", 8)
    assert word_runs("", 8) == set()


def test_the_command_line_prints_each_shortlist_under_its_name(
    database: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    arguments = [str(database), "city planning", "--vocabulary", "lcsh", "--vocabulary", "fast"]

    assert search_main(arguments) == 0
    printed = capsys.readouterr().out
    assert printed.index("LCSH topical") < printed.index("FAST topical")
    assert "  1. exact   City planning" in printed
    assert "LCGFT" not in printed
    assert "ODC Attribution License" in printed


def test_deleted_headings_are_never_suggested(vocab: VocabDatabase) -> None:
    assert DELETED not in [c.uri for c in vocab.search("!Kung (African people)--History")]


def test_a_deleted_headings_wording_finds_what_replaced_it(vocab: VocabDatabase) -> None:
    hits = vocab.search("!Kung (African people)--History")

    first = next(c for c in hits if c.vocabulary == "fast")
    assert (first.label, first.rank) == ("!Kung (African people)", 1)
    assert (first.matched_on, first.matched_text) == ("replaced", "!Kung (African people)--History")
    assert DELETED not in [c.uri for c in hits]


def with_replacements(database: Path, tmp_path: Path, changes: list[tuple[str, str]]) -> Path:
    """A copy of the database where each (old, new) pair marks old deleted, replaced by new."""
    copy = tmp_path / "vocab.sqlite"
    shutil.copy(database, copy)
    db = sqlite3.connect(copy)
    for old, new in changes:
        old_id = db.execute("SELECT id FROM headings WHERE uri = ?", (old,)).fetchone()[0]
        new_id, label = db.execute(
            "SELECT id, label FROM headings WHERE uri = ?", (new,)
        ).fetchone()
        db.execute("UPDATE headings SET status = 'deleted' WHERE id = ?", (old_id,))
        # A build indexes current headings only, so take the old one out of word search.
        old_label = db.execute("SELECT label FROM headings WHERE id = ?", (old_id,)).fetchone()[0]
        db.execute(
            "INSERT INTO heading_fts (heading_fts, rowid, label) VALUES ('delete', ?, ?)",
            (old_id, old_label),
        )
        for variant_id, variant in db.execute(
            "SELECT id, label FROM variants WHERE heading_id = ?", (old_id,)
        ).fetchall():
            db.execute(
                "INSERT INTO variant_fts (variant_fts, rowid, label) VALUES ('delete', ?, ?)",
                (variant_id, variant),
            )
        db.execute(
            "INSERT INTO relations (heading_id, kind, target_uri, target_label, target_id) "
            "VALUES (?, 'replaced_by', ?, ?, ?)",
            (old_id, new, label, new_id),
        )
    db.commit()
    db.close()
    return copy


KUNG = "http://id.worldcat.org/fast/793677"


def test_a_replacement_that_was_itself_replaced_is_followed(database: Path, tmp_path: Path) -> None:
    vocab = VocabDatabase(with_replacements(database, tmp_path, [(KUNG, ROCK_MUSIC)]))
    try:
        replaced = vocab.search("!Kung (African people)--History")
    finally:
        vocab.close()
    assert [(c.uri, c.matched_on) for c in replaced if c.matched_on == "replaced"] == [
        (ROCK_MUSIC, "replaced")
    ]
    assert KUNG not in [c.uri for c in replaced]


def test_replacements_that_loop_end_quietly(database: Path, tmp_path: Path) -> None:
    looped = with_replacements(database, tmp_path, [(KUNG, ROCK_MUSIC), (ROCK_MUSIC, KUNG)])
    vocab = VocabDatabase(looped)
    try:
        hits = vocab.search("!Kung (African people)--History")
    finally:
        vocab.close()
    assert "replaced" not in [c.matched_on for c in hits]


def test_the_command_line_says_what_a_result_replaces(
    database: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert search_main([str(database), "!Kung (African people)--History"]) == 0

    assert '(replaces "!Kung (African people)--History")' in capsys.readouterr().out


def test_a_deleted_heading_can_still_be_looked_up(vocab: VocabDatabase) -> None:
    detail = vocab.heading(DELETED)

    assert detail is not None and detail["status"] == "deleted"
    relations = detail["relations"]
    assert isinstance(relations, list)
    assert "!Kung (African people)" in [
        r["target_label"] for r in relations if r["kind"] == "replaced_by"
    ]


def test_narrower_terms_come_from_other_records_broader_links(vocab: VocabDatabase) -> None:
    detail = vocab.heading(POPULAR_MUSIC)

    assert detail is not None
    assert detail["narrower"] == [{"uri": ROCK_MUSIC, "label": "Rock music"}]


def build_from(tmp_path: Path, topical: str) -> Path:
    source = tmp_path / "source"
    source.mkdir()
    (source / "FASTTopical.marcxml").write_text(topical, encoding="utf-8")
    return build.build(
        build.find_fast_files(source),
        FIXTURES / "lcc-outline.txt",
        tmp_path / "vocab.sqlite",
        "2026-01-01",
        log=io.StringIO(),
    )


def test_a_broader_term_given_only_by_its_wording_is_still_linked(tmp_path: Path) -> None:
    # LC's own records often name a broader term without its identifier.
    topical = (FIXTURES / "FASTTopical.marcxml").read_text(encoding="utf-8")
    assert topical.count(ROCK_MUSIC_BROADER) == 1
    vocab = VocabDatabase(build_from(tmp_path, topical.replace(ROCK_MUSIC_BROADER, "")))
    try:
        popular = vocab.heading(POPULAR_MUSIC)
        rock = vocab.heading(ROCK_MUSIC)
        assert popular is not None and rock is not None
        assert popular["narrower"] == [{"uri": ROCK_MUSIC, "label": "Rock music"}]
        relations = rock["relations"]
        assert isinstance(relations, list)
        assert {
            "kind": "broader",
            "target_uri": POPULAR_MUSIC,
            "target_label": "Popular music",
            "target_status": "current",
            "position": None,
        } in relations
    finally:
        vocab.close()


def test_a_deleted_broader_term_is_shown_as_deleted(tmp_path: Path) -> None:
    topical = (FIXTURES / "FASTTopical.marcxml").read_text(encoding="utf-8")
    assert topical.count(CITY_PLANNING_BROADER) == 1
    pointed = topical.replace(CITY_PLANNING_BROADER, "(OCoLC)fst00793679</subfield>")
    vocab = VocabDatabase(build_from(tmp_path, pointed))
    try:
        detail = vocab.heading(CITY_PLANNING)
        assert detail is not None
        relations = detail["relations"]
        assert isinstance(relations, list)
        statuses = {r["target_uri"]: r["target_status"] for r in relations}
        assert statuses[DELETED] == "deleted"
        # A term outside the sample data has no status at all.
        assert None in statuses.values()
    finally:
        vocab.close()


def test_each_vocabulary_gets_its_own_places(database: Path, tmp_path: Path) -> None:
    copy = tmp_path / "vocab.sqlite"
    shutil.copy(database, copy)
    db = sqlite3.connect(copy)
    for n in range(6):
        label = f"Rock music {n}"
        cursor = db.execute(
            "INSERT INTO headings (uri, local_id, vocabulary, category, marc_tag, label, "
            "label_key, status, source_id) VALUES (?, ?, 'lcsh', 'topical', '150', ?, ?, "
            "'current', 1)",
            (f"http://id.loc.gov/authorities/subjects/sh{n}", f"sh{n}", label, label.casefold()),
        )
        db.execute(
            "INSERT INTO heading_fts (rowid, label) VALUES (?, ?)", (cursor.lastrowid, label)
        )
    db.commit()
    db.close()

    vocab = VocabDatabase(copy)
    try:
        hits = vocab.search("rock music", per_category=3)
    finally:
        vocab.close()
    assert ROCK_MUSIC in [c.uri for c in hits if c.vocabulary == "fast"]
    assert len([c for c in hits if c.vocabulary == "lcsh"]) == 3


def test_class_numbers_point_into_the_outline(vocab: VocabDatabase) -> None:
    detail = vocab.heading(ROCK_MUSIC)

    assert detail is not None
    numbers = detail["class_numbers"]
    assert isinstance(numbers, list)
    assert numbers[0]["start"] == "ML3533.8"
    assert numbers[0]["outline_path"] == (
        "Literature on music > History and criticism > Popular music"
    )


def test_a_made_up_link_is_not_found(vocab: VocabDatabase) -> None:
    assert vocab.heading("http://id.worldcat.org/fast/999999999") is None


@pytest.mark.parametrize("phrase", ["", " -- ", 'rock" OR (', "NEAR/3 *", "a:b ^c"])
def test_odd_input_never_breaks_search(vocab: VocabDatabase, phrase: str) -> None:
    vocab.search(phrase)


def test_the_database_records_sources_and_the_fast_notice(vocab: VocabDatabase) -> None:
    assert vocab.snapshot_date == "2026-01-01"
    assert any("ODC Attribution License" in notice for notice in vocab.notices())


def clashing_files(folder: Path) -> dict[str, build.SourceFile]:
    """The sample place, plus an event given the same identifier (OCLC's release does this)."""
    folder.mkdir()
    shutil.copy(FIXTURES / "FASTGeographic.marcxml", folder)
    place = (FIXTURES / "FASTGeographic.marcxml").read_text(encoding="utf-8")
    event = place.replace('tag="151"', 'tag="147"').replace(">California<", ">Gold rush<")
    (folder / "FASTEvent.marcxml").write_text(event, encoding="utf-8")
    return build.find_fast_files(folder)


def build_clashing(tmp_path: Path) -> Path:
    return build.build(
        clashing_files(tmp_path / "source"),
        FIXTURES / "lcc-outline.txt",
        tmp_path / "vocab.sqlite",
        "2026-01-01",
        log=io.StringIO(),
    )


def test_an_identifier_used_for_two_headings_is_never_suggested(tmp_path: Path) -> None:
    vocab = VocabDatabase(build_clashing(tmp_path))
    try:
        assert vocab.search("Santa Cruz") == []
        detail = vocab.heading("http://id.worldcat.org/fast/1205880")
        assert detail is not None and detail["status"] == "conflict"
        # Events load first, so the place is the second heading with this identifier.
        assert detail["conflicts"] == [
            {"category": "geographic", "label": "California--Santa Cruz"}
        ]
    finally:
        vocab.close()


def test_many_reused_identifiers_stop_the_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(build, "MAX_ID_CONFLICTS", 0)

    with pytest.raises(build.BuildError, match="used twice"):
        build_clashing(tmp_path)


def test_only_a_repeated_identifier_is_skipped_quietly() -> None:
    db = sqlite3.connect(":memory:")
    db.executescript(TABLES)
    db.execute(
        "INSERT INTO sources (id, vocabulary, file_name, url, sha256, license_notice) "
        "VALUES (1, 'fast', 'f', 'u', 'h', 'n')"
    )
    writer = build._Writer(db, Outline(parse_outline(["QD1-999\tChemistry"])))
    broken = Heading("http://id.worldcat.org/fast/1", None, "fast", "topical", "150", "X")  # type: ignore[arg-type]

    with pytest.raises(sqlite3.IntegrityError):
        writer.add_heading(broken, 1)
    assert writer.conflicts == 0


def test_terms_given_by_wording_are_linked_through_the_wording_index(
    database: Path, tmp_path: Path
) -> None:
    # The build links terms before it gathers statistics, so check the plan without them.
    copy = tmp_path / "vocab.sqlite"
    shutil.copy(database, copy)
    db = sqlite3.connect(copy)
    db.execute("DROP TABLE IF EXISTS sqlite_stat1")
    db.commit()
    db.close()
    db = sqlite3.connect(copy)
    db.create_function("label_key", 1, str.casefold)
    plan = " ".join(row[3] for row in db.execute("EXPLAIN QUERY PLAN " + build.LINK_BY_WORDING))
    db.close()

    assert "headings_label_key" in plan
    assert "headings_list" not in plan


def test_an_existing_snapshot_is_not_replaced_unless_asked(database: Path, tmp_path: Path) -> None:
    destination = tmp_path / "vocab.sqlite"
    shutil.copy(database, destination)

    def rebuild(replace: bool) -> Path:
        return build.build(
            build.find_fast_files(FIXTURES),
            FIXTURES / "lcc-outline.txt",
            destination,
            "2026-01-01",
            log=io.StringIO(),
            replace=replace,
        )

    with pytest.raises(build.BuildError, match="already exists"):
        rebuild(replace=False)
    assert rebuild(replace=True) == destination


def test_fast_files_are_found_inside_oclc_zips(tmp_path: Path) -> None:
    with zipfile.ZipFile(tmp_path / "body.zip", "w") as archive:
        archive.write(FIXTURES / "FASTGeographic.marcxml", "FASTGeographic.marcxml")
        archive.writestr("License.txt", "license")

    files = build.find_fast_files(tmp_path)

    assert list(files) == ["FASTGeographic.marcxml"]
    with files["FASTGeographic.marcxml"].open() as stream:
        assert stream.read(5) == b"<?xml"


def test_two_copies_of_a_file_are_refused(tmp_path: Path) -> None:
    for folder in ("old", "new"):
        (tmp_path / folder).mkdir()
        shutil.copy(FIXTURES / "FASTGeographic.marcxml", tmp_path / folder)

    with pytest.raises(build.BuildError, match="two copies"):
        build.find_fast_files(tmp_path)


def test_a_build_missing_files_is_refused_unless_allowed(tmp_path: Path) -> None:
    arguments = [
        "--fast-dir",
        str(FIXTURES),
        "--lc-dir",
        str(FIXTURES),
        "--lcc-outline",
        str(FIXTURES / "lcc-outline.txt"),
        "--out",
        str(tmp_path),
        "--snapshot",
        "2026-01-01",
    ]

    with pytest.raises(SystemExit):
        build.main(arguments)
    assert build.main([*arguments, "--allow-partial"]) == 0
    assert (tmp_path / "2026-01-01" / "vocab.sqlite").is_file()


def test_a_failed_build_leaves_nothing_behind(tmp_path: Path) -> None:
    (tmp_path / "source").mkdir()
    broken = tmp_path / "source" / "FASTGeographic.marcxml"
    broken.write_text("<collection><record>", encoding="utf-8")
    destination = tmp_path / "out" / "vocab.sqlite"

    with pytest.raises(SyntaxError):
        build.build(
            build.find_fast_files(tmp_path / "source"),
            FIXTURES / "lcc-outline.txt",
            destination,
            "2026-01-01",
            log=io.StringIO(),
        )

    assert list(destination.parent.iterdir()) == []


# --- phrases written as LC builds headings (ADR 0007) ----------------------------------


def lcsh_topics(vocab: VocabDatabase, phrase: str) -> list[tuple[str, str, str]]:
    hits = vocab.search(phrase, categories={"topical"}, vocabularies={"lcsh"})
    return [(c.label, c.matched_on, c.matched_text) for c in hits]


def test_a_phrases_main_heading_comes_before_headings_that_share_its_words(
    vocab: VocabDatabase,
) -> None:
    # "Land use--Planning" has every word of the phrase, but the cataloger wrote
    # "Planning" as the main heading.
    found = lcsh_topics(vocab, "Planning -- Land use")

    assert found[0] == ("Planning", "main", "Planning")
    assert found[1][0] == "Land use--Planning"


def test_dashes_match_with_or_without_spaces(vocab: VocabDatabase) -> None:
    assert lcsh_topics(vocab, "Land use -- Planning")[0] == (
        "Land use--Planning",
        "exact",
        "Land use--Planning",
    )


def test_the_longest_established_part_comes_first(vocab: VocabDatabase) -> None:
    found = lcsh_topics(vocab, "Land use -- Planning -- Oregon")

    assert found[0] == ("Land use--Planning", "main", "Land use--Planning")


def test_a_main_heading_is_found_by_its_alternate_forms(vocab: VocabDatabase) -> None:
    assert lcsh_topics(vocab, "Urban planning -- Oregon")[0] == (
        "City planning",
        "main",
        "Urban planning",
    )
    # LC keeps a replaced heading's old wording as an alternate form of the new one.
    assert lcsh_topics(vocab, "Child concentration camp inmates -- Oregon")[0] == (
        "Child internment camp inmates",
        "main",
        "Child concentration camp inmates",
    )


def test_a_phrase_splits_into_its_main_heading_and_subdivisions() -> None:
    assert heading_parts("Ghosts -- Minnesota") == ["Ghosts", "Minnesota"]
    assert heading_parts("Music--Psychological aspects") == ["Music", "Psychological aspects"]
    assert heading_parts("Ghosts") == ["Ghosts"]
    assert heading_parts(" -- ") == []
