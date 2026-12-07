import sqlite3
from pathlib import Path

import pytest

from metablue_vocab import build, fast
from metablue_vocab.lcc import Outline, parse_outline
from metablue_vocab.marc import DataField, iter_records
from metablue_vocab.model import Heading
from metablue_vocab.text import fts_query, label_key

FIXTURES = Path(__file__).parent / "fixtures"


def headings(file_name: str) -> dict[str, Heading]:
    category, tag = fast.FACET_FILES[file_name]
    with (FIXTURES / file_name).open("rb") as stream:
        parsed = [fast.parse_heading(r, category, tag) for r in iter_records(stream)]
    return {h.local_id: h for h in parsed if h is not None}


@pytest.fixture
def outline() -> Outline:
    text = (FIXTURES / "lcc-outline.txt").read_text(encoding="utf-8")
    return Outline(parse_outline(text.splitlines()))


def test_current_heading_keeps_what_the_record_gives() -> None:
    city = headings("FASTTopical.marcxml")["fst00862177"]

    assert city.uri == "http://id.worldcat.org/fast/862177"
    assert (city.label, city.category, city.status) == ("City planning", "topical", "current")
    assert {"Urban planning", "Cities and towns--Planning"} <= set(city.variants)
    broader = {r.target_label: r.target_uri for r in city.relations if r.kind == "broader"}
    assert broader["Land use--Planning"] == "http://id.worldcat.org/fast/991528"
    assert [(k.vocabulary, k.lc_id, k.label) for k in city.lc_links] == [
        ("lcsh", "sh85026282", "City planning")
    ]
    assert city.lc_links[0].uri == "http://id.loc.gov/authorities/subjects/sh85026282"
    assert {"wikidata", "wikipedia", "gnd", "ram"} <= {e.source for e in city.external_links}
    assert ("HT165.5", "HT169.5") in [(n.start, n.end) for n in city.class_numbers]
    assert city.usage_lc is not None and city.usage_wc is not None


def test_deleted_heading_is_marked_and_says_what_replaced_it() -> None:
    found = headings("FASTTopical.marcxml")

    deleted = found["fst00793679"]
    assert deleted.status == "deleted"
    assert [r.target_uri for r in deleted.relations if r.kind == "replaced_by"] == [
        "http://id.worldcat.org/fast/793677",
        "http://id.worldcat.org/fast/1411628",
    ]
    assert found["fst00793677"].status == "current"


def test_place_keeps_its_lc_name_id_and_coordinates() -> None:
    place = headings("FASTGeographic.marcxml")["fst01205880"]

    assert place.label == "California--Santa Cruz"
    assert ("lcnaf", "n79083269") in [(k.vocabulary, k.lc_id) for k in place.lc_links]
    assert "http://id.loc.gov/authorities/names/n79083269" in [k.uri for k in place.lc_links]
    assert "geonames" in [e.source for e in place.external_links]
    assert place.coordinates is not None


def test_control_codes_never_end_up_in_a_heading() -> None:
    # library-match joined $w into labels, giving headings like "Literacy programs nnd".
    datafield = DataField(
        "450", " ", " ", (("a", "Literacy programs"), ("w", "nnd"), ("x", "History"))
    )

    assert fast.assemble_label(datafield) == "Literacy programs--History"


def class_field(*subfields: tuple[str, str]) -> DataField:
    return DataField("053", " ", "0", subfields)


@pytest.mark.parametrize(
    ("subfields", "expected"),
    [
        (
            (("a", "ML3469"), ("b", "ML3541"), ("c", "Popular music")),
            ("ML3469", "ML3541", "Popular music"),
        ),
        ((("a", "PS861"), ("b", "862")), ("PS861", "PS862", None)),
        ((("a", "PQ6662."), ("b", "A64")), ("PQ6662.", None, None)),
        ((("a", "ML421.R64"), ("b", "Biography")), ("ML421.R64", None, "Biography")),
        ((("a", "KF"),), ("KF", None, None)),
    ],
)
def test_class_numbers_are_tidied(
    subfields: tuple[tuple[str, str], ...], expected: tuple[str, str | None, str | None]
) -> None:
    number = fast.class_number(class_field(*subfields))

    assert number is not None
    assert (number.start, number.end, number.caption) == expected


@pytest.mark.parametrize("value", ["e-gr---", "n-us-mi", "123", ""])
def test_things_that_are_not_class_numbers_are_left_out(value: str) -> None:
    assert fast.class_number(class_field(("a", value))) is None


def test_heading_under_the_wrong_tag_is_an_error() -> None:
    with (FIXTURES / "FASTGeographic.marcxml").open("rb") as stream:
        record = next(iter_records(stream))

    with pytest.raises(ValueError, match="expected 150"):
        fast.parse_heading(record, "topical", "150")


def test_exact_matching_ignores_how_accents_are_stored() -> None:
    assert label_key("Métis  People") == label_key("Métis people")
    assert label_key("Chemistry, Organic") != label_key("Chemistry Organic")


def test_search_words_are_quoted_so_they_cannot_act_as_query_syntax() -> None:
    assert fts_query('rock" NOT NEAR(') == '"rock" OR "NOT" OR "NEAR"'
    assert fts_query("history of the city") == '"history" OR "city"'
    assert fts_query("the") == '"the"'
    assert fts_query(" -- ") is None


def test_outline_path_and_lookup(outline: Outline) -> None:
    home = outline.locate("HT165.5", "HT169.5")
    assert home is not None and home.code == "HT165.5-169.9"
    assert outline.path(home) == ["Urban groups. The city. Urban sociology", "City planning"]

    music = outline.locate("ML3533.8", "ML3534.6")
    assert music is not None and music.caption == "Popular music"
    assert outline.path(music) == ["Literature on music", "History and criticism", "Popular music"]


def test_outline_handles_class_spans_and_unknown_numbers(outline: Outline) -> None:
    law = outline.locate("KJC1621")
    assert law is not None and law.code == "KJA-KKZ"
    assert outline.locate("ZZ12") is None
    assert outline.locate("not a number") is None


def test_outline_rejects_a_repeated_range() -> None:
    with pytest.raises(ValueError, match="twice"):
        parse_outline(["QD1-999\tChemistry", "QD1-999\tChemistry again"])


def test_the_outline_kept_in_the_project_is_complete() -> None:
    lines = build.SHIPPED_OUTLINE.read_text(encoding="utf-8").splitlines()
    ranges = parse_outline(lines)

    assert len(ranges) == 6571
    music = Outline(ranges).locate("ML3533.8", "ML3534.6")
    assert music is not None and music.caption == "Popular music"


def test_the_build_uses_the_projects_outline_unless_told_otherwise(tmp_path: Path) -> None:
    fixtures = Path(__file__).parent / "fixtures"
    arguments = ["--fast-dir", str(fixtures), "--lc-dir", str(fixtures), "--out", str(tmp_path)]

    assert build.main([*arguments, "--snapshot", "2026-01-01", "--allow-partial"]) == 0

    db = sqlite3.connect(tmp_path / "2026-01-01" / "vocab.sqlite")
    (count,) = db.execute("SELECT count(*) FROM lcc_ranges").fetchone()
    db.close()
    assert count == 6571
