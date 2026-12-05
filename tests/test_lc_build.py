"""Building a snapshot with LCSH and LCGFT alongside FAST (ADR 0004)."""

import gzip
import io
import json
import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest

from metablue_vocab import build
from metablue_vocab.search import VocabDatabase

FIXTURES = Path(__file__).parent / "fixtures"
SH = "http://id.loc.gov/authorities/subjects/"
GF = "http://id.loc.gov/authorities/genreForms/"
CITY_PLANNING = SH + "sh85026282"
CIVIC_IMPROVEMENT = SH + "sh85026300"


def build_with_lc(tmp: Path, lc_dir: Path = FIXTURES, log: io.StringIO | None = None) -> Path:
    return build.build(
        build.find_fast_files(FIXTURES),
        FIXTURES / "lcc-outline.txt",
        tmp / "vocab.sqlite",
        "2026-01-01",
        log=log or io.StringIO(),
        lc_files=build.find_lc_files(lc_dir),
    )


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, str]:
    log = io.StringIO()
    path = build_with_lc(tmp_path_factory.mktemp("lc"), log=log)
    return path, log.getvalue()


@pytest.fixture
def vocab(built: tuple[Path, str]) -> Iterator[VocabDatabase]:
    opened = VocabDatabase(built[0])
    yield opened
    opened.close()


def detail(vocab: VocabDatabase, uri: str) -> dict[str, object]:
    found = vocab.heading(uri)
    assert found is not None
    return found


def rows(found: dict[str, object], key: str) -> list[dict[str, object]]:
    value = found[key]
    assert isinstance(value, list)
    return value


def test_lcsh_links_point_at_headings_in_the_same_snapshot(vocab: VocabDatabase) -> None:
    city = detail(vocab, CITY_PLANNING)

    assert (city["vocabulary"], city["form"], city["status"]) == ("lcsh", "simple", "current")
    broader = {r["target_uri"]: r for r in rows(city, "relations") if r["kind"] == "broader"}
    assert broader[SH + "sh85074348"]["target_label"] == "Land use--Planning"
    assert broader[SH + "sh85074348"]["target_status"] == "current"
    # A broader term outside the sample data has no status.
    assert broader[SH + "sh2024002386"]["target_status"] is None


def test_lcsh_narrower_terms_come_from_broader_links(vocab: VocabDatabase) -> None:
    popular = detail(vocab, SH + "sh85088865")

    assert {"uri": SH + "sh85114675", "label": "Rock music"} in rows(popular, "narrower")


def test_related_terms_are_listed_once_each_way(vocab: VocabDatabase) -> None:
    def related(uri: str) -> list[object]:
        found = rows(detail(vocab, uri), "relations")
        return [r["target_uri"] for r in found if r["kind"] == "related"]

    assert related(CITY_PLANNING).count(CIVIC_IMPROVEMENT) == 1
    assert related(CIVIC_IMPROVEMENT).count(CITY_PLANNING) == 1


def test_a_related_term_listed_on_one_side_only_gets_the_other_side(tmp_path: Path) -> None:
    lc_dir = tmp_path / "lc"
    lc_dir.mkdir()
    lines = []
    for line in (FIXTURES / "subjects.madsrdf.jsonld").read_text(encoding="utf-8").splitlines():
        data = json.loads(line)
        for node in data["@graph"]:
            if node.get("@id") == CIVIC_IMPROVEMENT:
                del node["madsrdf:hasReciprocalAuthority"]
        lines.append(json.dumps(data))
    (lc_dir / "subjects.madsrdf.jsonld").write_text("\n".join(lines), encoding="utf-8")
    log = io.StringIO()

    vocab = VocabDatabase(build_with_lc(tmp_path, lc_dir, log))
    try:
        civic = rows(detail(vocab, CIVIC_IMPROVEMENT), "relations")
        assert [r["target_uri"] for r in civic if r["kind"] == "related"] == [CITY_PLANNING]
    finally:
        vocab.close()
    assert "1 related links added for the other side" in log.getvalue()


def test_a_deleted_heading_points_to_its_replacement_in_lcgft(vocab: VocabDatabase) -> None:
    films = detail(vocab, SH + "sh2007004004")

    assert films["status"] == "deleted"
    replaced = [r for r in rows(films, "relations") if r["kind"] == "replaced_by"]
    assert [(r["target_uri"], r["target_label"], r["target_status"]) for r in replaced] == [
        (GF + "gf2011026005", "Action and adventure films", "current")
    ]
    hits = vocab.search("Action and adventure films")
    assert SH + "sh2007004004" not in [c.uri for c in hits]
    assert GF + "gf2011026005" in [c.uri for c in hits if c.vocabulary == "lcgft"]


def test_lc_keeps_a_deleted_wording_as_another_form_of_its_replacement(
    vocab: VocabDatabase,
) -> None:
    hits = vocab.search("Child concentration camp inmates")

    assert (hits[0].uri, hits[0].matched_on) == (SH + "sh2021004026", "exact")
    assert SH + "sh00000273" not in [c.uri for c in hits]


def test_subdivision_records_are_never_suggested_but_can_be_looked_up(
    vocab: VocabDatabase,
) -> None:
    subdivisions = {SH + "sh00002512", SH + "sh00005628"}
    for phrase in ("Effect of logging on", "English influences"):
        assert not subdivisions & {c.uri for c in vocab.search(phrase)}, phrase
    # The pre-combined heading that uses the subdivision is still found.
    assert SH + "sh00000140" in [c.uri for c in vocab.search("English influences")]

    logging = detail(vocab, SH + "sh00002512")
    assert (logging["form"], logging["status"]) == ("subdivision", "current")


def test_a_precombined_heading_is_found_and_lists_its_parts(vocab: VocabDatabase) -> None:
    hits = vocab.search("Land use--Planning", categories={"topical"})
    assert (SH + "sh85074348", "exact") in [(c.uri, c.matched_on) for c in hits]

    combined = detail(vocab, SH + "sh00000140")
    parts = [r for r in rows(combined, "relations") if r["kind"] == "component"]
    assert [(p["position"], p["target_label"], p["target_status"]) for p in parts] == [
        (1, "Architecture, Domestic", None),
        (2, "English influences", "current"),
    ]


def test_a_place_is_found_by_lcs_subdivision_form(vocab: VocabDatabase) -> None:
    hits = vocab.search("Oregon--Trail Creek Watershed (Jackson County)")
    assert (hits[0].uri, hits[0].matched_on) == (SH + "sh00000015", "exact")

    place = detail(vocab, SH + "sh00000015")
    assert {
        "label": "Oregon--Trail Creek Watershed (Jackson County)",
        "kind": "geographic_subdivision",
        "uri": SH + "sh00000015-781",
    } in rows(place, "variants")


def test_codes_and_earlier_wordings_are_kept(vocab: VocabDatabase) -> None:
    lake = detail(vocab, SH + "sh00000023")
    assert rows(lake, "codes") == [
        {"scheme": "gac", "code": "s-ag---"},
        {"scheme": "lc_pattern", "code": "H1145.5"},
    ]

    saki = detail(vocab, SH + "sh00000029")
    assert {"label": "Pale-headed saki", "kind": "earlier_form", "uri": None} in rows(
        saki, "variants"
    )


def test_fast_headings_find_their_lcsh_source_in_the_same_snapshot(vocab: VocabDatabase) -> None:
    fast_city = detail(vocab, "http://id.worldcat.org/fast/862177")

    links = rows(fast_city, "lc_links")
    assert links[0]["uri"] == CITY_PLANNING
    assert detail(vocab, CITY_PLANNING)["label"] == "City planning"


def test_lc_sources_are_recorded_with_their_dates_and_notice(
    vocab: VocabDatabase, built: tuple[Path, str]
) -> None:
    assert any(
        "Public domain in the United States" in n and "Subject" in n for n in vocab.notices()
    )
    log = built[1]
    assert "subjects.madsrdf.jsonld: " in log
    assert "1 generated_form" in log
    assert "1 generated place forms stored, 0 with no place heading left out" in log
    assert "LC's own narrower links:" in log


def test_the_download_date_comes_from_the_folder_name(tmp_path: Path) -> None:
    dated = tmp_path / "2026-12-03"
    dated.mkdir()
    packed = dated / "genreForms.madsrdf.jsonld.gz"
    packed.write_bytes(gzip.compress((FIXTURES / "genreForms.madsrdf.jsonld").read_bytes()))

    assert build.find_lc_files(tmp_path) == {"lcgft": packed}
    assert build._download_date(packed) == "2026-12-03"
    assert build._download_date(FIXTURES / "genreForms.madsrdf.jsonld") is None


def test_two_copies_of_an_lc_file_are_refused(tmp_path: Path) -> None:
    for folder in ("old", "new"):
        (tmp_path / folder).mkdir()
        shutil.copy(FIXTURES / "genreForms.madsrdf.jsonld", tmp_path / folder)

    with pytest.raises(build.BuildError, match="two copies"):
        build.find_lc_files(tmp_path)
