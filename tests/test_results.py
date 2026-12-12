"""First-round results for a second round, and choosing which phrases the recall check pools."""

import io
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from metablue_vocab import build, recall, results
from metablue_vocab.search import VocabDatabase

FIXTURES = Path(__file__).parent / "fixtures"
POPULAR_MUSIC = "http://id.loc.gov/authorities/subjects/sh85088865"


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


def books() -> list[dict[str, Any]]:
    return [
        {
            "id": "b1",
            "subjects": [{"kind": "topic", "subfields": [["a", "Rock music"]]}],
            "phrases": {
                "title": ["Electric guitars"],
                "model": ["popular music", "Santa Cruz (Calif.)"],
                "again": ["Rock music"],
            },
        },
        {
            "id": "b2",
            "subjects": [{"kind": "genre", "subfields": [["a", "Maps"]]}],
            "phrases": {"title": ["Maps of the coast"], "model": []},
        },
    ]


def test_each_phrase_gets_its_top_results_with_scope_notes(vocab: VocabDatabase) -> None:
    rows = results.first_results(vocab, books(), "model")

    assert [row["id"] for row in rows] == ["b1"]  # b2 has no model phrases
    music, place = rows[0]["phrases"]
    assert music["phrase"] == "popular music"
    first = music["results"][0]
    assert (first["uri"], first["vocabulary"], first["category"], first["rank"]) == (
        POPULAR_MUSIC,
        "lcsh",
        "topical",
        1,
    )
    assert first["matched_on"] == "exact"
    assert first["scope_note"].startswith("Here are entered popular vocal music")
    assert all(r["scope_note"] is None or r["scope_note"] for r in music["results"])
    lists = {(r["vocabulary"], r["category"]) for p in rows[0]["phrases"] for r in p["results"]}
    assert ("fast", "geographic") in lists
    assert lists <= results.LISTS  # no FAST topics, and no names


def test_results_never_include_lcs_own_headings_for_the_book(vocab: VocabDatabase) -> None:
    rows = results.first_results(vocab, books(), "model", per_list=1)

    written = json.dumps(rows)
    assert '"subjects"' not in written and "Rock music" not in written
    assert all(r["rank"] == 1 for p in rows[0]["phrases"] for r in p["results"])


def test_the_command_writes_one_line_per_book(
    database: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "recall-input.jsonl"
    source.write_text("".join(json.dumps(b) + "\n" for b in books()), encoding="utf-8")
    out = tmp_path / "out" / "first-results.jsonl"

    assert results.main([str(database), str(source), str(out), "--source", "title"]) == 0

    lines = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert [line["id"] for line in lines] == ["b1", "b2"]
    assert "2 phrases from 2 books (word search, snapshot 2026-01-01)" in capsys.readouterr().out


def test_choosing_sources_pools_only_those(vocab: VocabDatabase) -> None:
    result = recall.measure(vocab, recall.choose_sources(books(), ["title", "again"]))

    assert set(result.by_source) == {"again", "title", "all"}
    assert result.phrases == {"again": 1, "title": 2, "all": 3}
    assert result.by_source["again"]["every kind"].found[5] == 1  # Rock music
    assert recall.choose_sources(books(), ["title"])[0]["phrases"] == {
        "title": ["Electric guitars"]
    }


def test_the_recall_command_takes_sources(
    database: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "recall-input.jsonl"
    source.write_text("".join(json.dumps(b) + "\n" for b in books()), encoding="utf-8")
    out = tmp_path / "recall.json"

    args = [str(database), str(source), "--out", str(out), "--sources", "title, model"]
    assert recall.main(args) == 0
    saved = json.loads(out.read_text(encoding="utf-8"))
    assert saved["sources"] == ["title", "model"]
    assert set(saved["by_source"]) == {"model", "title", "all"}

    with pytest.raises(SystemExit):
        recall.main([str(database), str(source), "--sources", "model,nowhere"])
    assert "no phrases from: nowhere" in capsys.readouterr().err
