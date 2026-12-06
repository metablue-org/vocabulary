"""Shortlist recall, on the small real records in tests/fixtures and made-up books."""

import io
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from metablue_vocab import build, recall
from metablue_vocab.search import VocabDatabase

FIXTURES = Path(__file__).parent / "fixtures"
LAND_USE_PLANNING = "http://id.loc.gov/authorities/subjects/sh85074348"
SANTA_CRUZ = "http://id.worldcat.org/fast/1205880"
CHILD_INTERNMENT = "http://id.loc.gov/authorities/subjects/sh2021004026"
MAPS = "http://id.loc.gov/authorities/genreForms/gf2011026387"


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


def subject(kind: str, *subfields: tuple[str, str]) -> dict[str, Any]:
    return {"kind": kind, "subfields": [list(pair) for pair in subfields]}


def books() -> list[dict[str, Any]]:
    return [
        {
            "id": "b1",
            "subjects": [
                subject("topic", ("a", "Land use"), ("x", "Planning"), ("z", "Oregon")),
                subject("place", ("a", "Santa Cruz (Calif.)"), ("v", "Maps")),
                subject("genre", ("a", "Maps")),
                subject("name", ("a", "Muir, John"), ("d", "1838-1914")),
                subject("topic", ("a", "Child concentration camp inmates")),
                subject("topic", ("a", "No such heading"), ("x", "History")),
            ],
            "phrases": {"title": ["land use planning"], "model": ["Maps", "rock music"]},
        },
        {
            "id": "b2",
            "subjects": [subject("topic", ("a", "Rock music"))],
            "phrases": {"title": ["Electric guitars"], "model": []},
        },
    ]


def test_a_heading_is_tried_from_its_full_wording_down_to_its_main_heading() -> None:
    assert recall.wordings([["a", "Land use"], ["x", "Planning"], ["z", "Oregon"]]) == [
        "Land use--Planning--Oregon",
        "Land use--Planning",
        "Land use",
    ]
    assert recall.wordings([["a", "Corporations"], ["b", "Finance"]]) == ["Corporations Finance"]
    assert recall.wordings([["x", "History"]]) == []


def test_lc_headings_match_the_longest_established_heading(vocab: VocabDatabase) -> None:
    topic = recall.match(vocab, "b1", books()[0]["subjects"][0])
    place = recall.match(vocab, "b1", books()[0]["subjects"][1])
    replaced = recall.match(vocab, "b1", books()[0]["subjects"][4])

    assert topic is not None and (topic.uri, topic.wording) == (
        LAND_USE_PLANNING,
        "Land use--Planning",
    )
    assert place is not None and (place.uri, place.vocabulary, place.how) == (
        SANTA_CRUZ,
        "fast",
        "lc_form",
    )
    assert replaced is not None and (replaced.uri, replaced.how) == (CHILD_INTERNMENT, "replaced")
    assert recall.match(vocab, "b1", books()[0]["subjects"][3]) is None  # names aren't sought


def test_recall_counts_what_each_source_finds(vocab: VocabDatabase) -> None:
    result = recall.measure(vocab, books())

    assert result.lc_headings == {"topic": 4, "place": 1, "genre": 1, "name": 1}
    assert result.matched_by == {"label": 3, "lc_form": 1, "replaced": 1}
    assert result.shortened == 2  # Land use--Planning, and Santa Cruz without --Maps
    assert result.unmatched == [{"book": "b1", "kind": "topic", "lc": "No such heading--History"}]
    title, model, pooled = (result.by_source[s] for s in ("title", "model", "all"))
    assert (title["every kind"].books, title["every kind"].targets) == (2, 5)
    assert (
        title["every kind"].found[5] == 2
    )  # Land use--Planning, and Maps from the small genre list
    assert model["every kind"].books == 1  # b2 has no model phrases
    assert model["genre"].found[5] == 1
    assert model["topic"].found[5] == 0  # rock music isn't b1's topic
    assert pooled["every kind"].found[5] == 2
    assert {(m.book, m.uri) for m in result.misses} == {
        ("b1", SANTA_CRUZ),
        ("b1", CHILD_INTERNMENT),
        ("b2", "http://id.loc.gov/authorities/subjects/sh85114675"),
    }
    assert result.phrases == {"model": 2, "title": 2, "all": 4}


def test_a_phrase_that_comes_up_again_is_searched_once(vocab: VocabDatabase) -> None:
    seen: dict[str, dict[str, int]] = {}

    recall.best_ranks(vocab, ["Maps", "Maps"], seen)
    ranks = recall.best_ranks(vocab, ["Maps"], seen)

    assert list(seen) == ["Maps"]
    assert ranks[MAPS] == 1


def test_the_report_says_what_was_scored_and_found(vocab: VocabDatabase) -> None:
    text = recall.report(recall.measure(vocab, books()))

    assert "shortlist recall on 2 books" in text
    assert "1 names (not in the vocabulary), 1 headings with no match" in text
    assert "  all (2 books, 4 phrases searched)" in text
    assert "No such heading--History" in text


def test_the_command_saves_the_results(
    database: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "recall-input.jsonl"
    source.write_text("".join(json.dumps(b) + "\n" for b in books()), encoding="utf-8")
    out = tmp_path / "recall.json"

    assert recall.main([str(database), str(source), "--out", str(out)]) == 0

    saved = json.loads(out.read_text(encoding="utf-8"))
    assert saved["books"] == 2 and saved["depths"] == [5, 10, 20]
    assert saved["by_source"]["all"]["every kind"]["found"]["5"] == 2
    assert "Saved" in capsys.readouterr().out


def test_with_wording_finds_headings_by_exact_wording_only(vocab: VocabDatabase) -> None:
    assert vocab.with_wording("LAND USE--PLANNING", "lcsh") == [(LAND_USE_PLANNING, "label")]
    assert vocab.with_wording("Santa Cruz (Calif.)", "fast") == []
    assert vocab.with_wording("Santa Cruz (Calif.)", "fast", lc_forms=True) == [
        (SANTA_CRUZ, "lc_form")
    ]
    assert vocab.with_wording("English influences", "lcsh") == []  # a subdivision record
    assert vocab.with_wording("Child concentration camp inmates", "fast") == []
