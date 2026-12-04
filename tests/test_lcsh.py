import gzip
import json
from collections.abc import Mapping
from pathlib import Path

import pytest

from metablue_vocab import lcsh
from metablue_vocab.lcc import parse_class_text
from metablue_vocab.model import Heading, Relation

FIXTURES = Path(__file__).parent / "fixtures"
SH = "http://id.loc.gov/authorities/subjects/"
GF = "http://id.loc.gov/authorities/genreForms/"


def parse_all(file_name: str) -> dict[str, lcsh.Parsed]:
    vocabulary = lcsh.FILES[file_name]
    parsed = [lcsh.parse_line(line, vocabulary) for line in lcsh.iter_lines(FIXTURES / file_name)]
    keyed = {}
    for item in parsed:
        if item.heading is not None:
            keyed[item.heading.uri] = item
        elif item.generated_form is not None:
            keyed[item.generated_form.uri] = item
    return keyed


@pytest.fixture(scope="module")
def subjects() -> dict[str, lcsh.Parsed]:
    return parse_all("subjects.madsrdf.jsonld")


def heading(parsed: dict[str, lcsh.Parsed], uri: str) -> Heading:
    found = parsed[uri].heading
    assert found is not None
    return found


def test_a_heading_keeps_its_notes_links_and_class_numbers(
    subjects: dict[str, lcsh.Parsed],
) -> None:
    art = heading(subjects, SH + "sh00000134")

    assert (art.label, art.vocabulary, art.category, art.form) == (
        "Multimedia (Art)",
        "lcsh",
        "topical",
        "simple",
    )
    assert (art.marc_tag, art.status, art.local_id) == ("150", "current", "sh00000134")
    assert art.variants == ["Multi media (Art)"]
    assert art.relations == [Relation("broader", SH + "sh85008324", "")]
    assert [tag for tag, _ in art.notes] == ["680", "681"]
    assert art.notes[1][1] == "Note under [Mixed media (Art)]"
    assert [(n.start, n.end) for n in art.class_numbers] == [
        ("N6494.M78", None),
        ("N7433.92", None),
    ]


def test_lcs_own_narrower_list_is_kept_only_for_checking(subjects: dict[str, lcsh.Parsed]) -> None:
    parsed = subjects[SH + "sh00000134"]

    assert parsed.narrower == [SH + "sh2007005472"]
    assert parsed.heading is not None
    assert "narrower" not in {r.kind for r in parsed.heading.relations}


def test_a_precombined_heading_keeps_its_parts_in_order(subjects: dict[str, lcsh.Parsed]) -> None:
    combined = heading(subjects, SH + "sh00000140")

    assert combined.form == "precombined"
    parts = [r for r in combined.relations if r.kind == "component"]
    assert parts == [
        Relation("component", SH + "sh85006722", "Architecture, Domestic", 1),
        Relation("component", SH + "sh00005628", "English influences", 2),
    ]


def test_subdivision_records_are_marked_and_keep_lcs_instructions(
    subjects: dict[str, lcsh.Parsed],
) -> None:
    topical = heading(subjects, SH + "sh00002512")
    form = heading(subjects, SH + "sh00006088")

    assert (topical.form, topical.category, topical.marc_tag) == ("subdivision", "topical", "180")
    assert (form.form, form.category, form.marc_tag) == ("subdivision", "genre_form", "185")
    assert topical.notes[0] == (
        "680",
        "Use as a topical subdivision under individual animals and groups of animals.",
    )


def test_a_generated_place_form_belongs_to_its_place(subjects: dict[str, lcsh.Parsed]) -> None:
    parsed = subjects[SH + "sh00000015-781"]

    assert (parsed.kind, parsed.heading) == ("generated_form", None)
    assert parsed.generated_form == lcsh.GeneratedForm(
        SH + "sh00000015",
        SH + "sh00000015-781",
        "Oregon--Trail Creek Watershed (Jackson County)",
    )


def test_a_deleted_heading_keeps_its_wording_reason_and_replacements(
    subjects: dict[str, lcsh.Parsed],
) -> None:
    deleted = heading(subjects, SH + "sh00000273")

    assert (deleted.status, deleted.label, deleted.marc_tag) == (
        "deleted",
        "Child concentration camp inmates",
        "",
    )
    assert [r.target_uri for r in deleted.relations if r.kind == "replaced_by"] == [
        SH + "sh2021004026",
        SH + "sh2021004027",
    ]
    assert deleted.notes[0][0] == "682"


def test_a_replacement_can_be_in_another_vocabulary(subjects: dict[str, lcsh.Parsed]) -> None:
    films = heading(subjects, SH + "sh2007004004")

    assert [r.target_uri for r in films.relations] == [GF + "gf2011026005"]


def test_places_keep_their_area_code_and_pattern_group(subjects: dict[str, lcsh.Parsed]) -> None:
    lake = heading(subjects, SH + "sh00000023")

    assert lake.codes == [("gac", "s-ag---"), ("lc_pattern", "H1145.5")]


def test_an_earlier_wording_is_marked_as_earlier(subjects: dict[str, lcsh.Parsed]) -> None:
    saki = heading(subjects, SH + "sh00000029")

    assert saki.earlier_forms == ["Pale-headed saki"]
    assert saki.variants == ["Pithecia pithecia"]


def test_a_link_given_only_by_its_wording_keeps_the_wording(
    subjects: dict[str, lcsh.Parsed],
) -> None:
    companies = heading(subjects, SH + "sh00000533")

    assert Relation("broader", None, "Mormon pioneers") in companies.relations
    assert companies.notes[0][0] == "688"
    assert companies.notes[0][1].startswith("[Heading changed from Mormon handcart companies")


def test_a_class_range_given_as_text_is_split(subjects: dict[str, lcsh.Parsed]) -> None:
    music = heading(subjects, SH + "sh00000668")

    assert [(n.start, n.end) for n in music.class_numbers] == [("M20", "M39")]
    assert music.relations == [Relation("related", SH + "sh85106383", "")]


def test_the_newest_change_date_comes_from_the_admin_metadata(
    subjects: dict[str, lcsh.Parsed],
) -> None:
    assert subjects[SH + "sh85026282"].changed == "2026-04-07"


def test_lcgft_terms_are_genre_form_headings() -> None:
    terms = parse_all("genreForms.madsrdf.jsonld")
    maps = terms[GF + "gf2010025067"].heading

    assert maps is not None
    assert (maps.vocabulary, maps.category, maps.marc_tag, maps.form) == (
        "lcgft",
        "genre_form",
        "155",
        "simple",
    )
    assert maps.relations == [Relation("broader", GF + "gf2011026387", "")]


def line_with(*nodes: Mapping[str, object]) -> str:
    return json.dumps({"@graph": [dict(node) for node in nodes]})


RECORD: dict[str, object] = {
    "@id": SH + "sh1",
    "@type": ["madsrdf:Authority", "madsrdf:Topic"],
    "madsrdf:adminMetadata": [],
    "madsrdf:authoritativeLabel": {"@language": "en", "@value": "Testing"},
    "bflc:marcKey": "150  $aTesting",
}


def test_a_line_without_exactly_one_record_stops_the_build() -> None:
    with pytest.raises(ValueError, match="found 0"):
        lcsh.parse_line(line_with({"@id": "_:b1", "@type": "madsrdf:Topic"}), "lcsh")
    with pytest.raises(ValueError, match="found 2"):
        lcsh.parse_line(line_with(RECORD, {**RECORD, "@id": SH + "sh2"}), "lcsh")
    with pytest.raises(ValueError, match="@graph"):
        lcsh.parse_line(json.dumps({"@id": SH + "sh1"}), "lcsh")


def test_a_record_without_a_label_is_skipped() -> None:
    unlabeled = {k: v for k, v in RECORD.items() if k != "madsrdf:authoritativeLabel"}

    assert lcsh.parse_line(line_with(unlabeled), "lcsh").kind == "skipped"


def test_lcs_generated_editorial_note_is_left_out() -> None:
    noted = {
        **RECORD,
        "madsrdf:editorialNote": ["[Resource automatically generated from LCCN sh1]", "Real note"],
    }
    parsed = lcsh.parse_line(line_with(noted), "lcsh")

    assert parsed.heading is not None
    assert parsed.heading.notes == [("667", "Real note")]


def test_a_deleted_generated_place_form_is_skipped() -> None:
    gone = {
        **RECORD,
        "@id": SH + "sh1-781",
        "@type": ["madsrdf:DeprecatedAuthority", "madsrdf:HierarchicalGeographic"],
    }

    assert lcsh.parse_line(line_with(gone), "lcsh").kind == "skipped"


def test_compressed_files_are_read_as_lc_gives_them(tmp_path: Path) -> None:
    plain = (FIXTURES / "genreForms.madsrdf.jsonld").read_bytes()
    packed = tmp_path / "genreForms.madsrdf.jsonld.gz"
    packed.write_bytes(gzip.compress(plain))

    assert list(lcsh.iter_lines(packed)) == list(
        lcsh.iter_lines(FIXTURES / "genreForms.madsrdf.jsonld")
    )
    assert lcsh.download_url(packed.name) == (
        "https://id.loc.gov/download/authorities/genreForms.madsrdf.jsonld.gz"
    )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("QB454-QB454.2", ("QB454", "QB454.2", None)),
        ("M358-359", ("M358", "M359", None)),
        ("PL5489.3-.395", ("PL5489.3", "PL5489.395", None)),
        ("PR9408.R8-.R83", ("PR9408.R8", "PR9408.R83", None)),
        ("QL737.U53(Zoology)", ("QL737.U53", None, "Zoology")),
        ("QL638.S2-Zoology", ("QL638.S2", None, "Zoology")),
        ("D-F", ("D", None, None)),
        ("AN", ("AN", None, None)),
    ],
)
def test_class_numbers_written_as_text_are_tidied(
    text: str, expected: tuple[str, str | None, str | None]
) -> None:
    number = parse_class_text(text)

    assert number is not None
    assert (number.start, number.end, number.caption) == expected


def test_text_that_is_not_a_class_number_is_left_out() -> None:
    assert parse_class_text("n-us-or") is None
