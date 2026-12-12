"""Meaning-based search (ADR 0008), with the tiny model in tests/fixtures/meaning-model.

The tiny model knows a few words, with meanings set by hand: "zoning" means "planning",
"cartography" means "maps" and "townscape" means "civic" (see make_meaning_model.py).
Nothing here downloads anything.
"""

import hashlib
import io
import json
import shutil
import struct
import sys
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pytest

import metablue_vocab
from metablue_vocab import build, meaning, measure, recall, search
from metablue_vocab.search import VocabDatabase

FIXTURES = Path(__file__).parent / "fixtures"
TINY_MODEL = FIXTURES / "meaning-model"
LCSH = "http://id.loc.gov/authorities/subjects/"
PLANNING = LCSH + "sh85102696"
CITY_PLANNING = LCSH + "sh85026282"
CIVIC_IMPROVEMENT = LCSH + "sh85026300"
MAPS = "http://id.loc.gov/authorities/genreForms/gf2011026387"


@pytest.fixture(scope="module")
def database(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = build.build(
        build.find_fast_files(FIXTURES),
        FIXTURES / "lcc-outline.txt",
        tmp_path_factory.mktemp("vocab") / "vocab.sqlite",
        "2026-01-01",
        log=io.StringIO(),
        lc_files=build.find_lc_files(FIXTURES),
    )
    meaning.build(path, TINY_MODEL, log=io.StringIO())
    return path


@pytest.fixture
def vocab(database: Path) -> Iterator[VocabDatabase]:
    opened = VocabDatabase(database, meaning=True)
    yield opened
    opened.close()


def shortlist(results: list[search.Candidate], vocabulary: str, category: str) -> list[str]:
    return [c.label for c in results if (c.vocabulary, c.category) == (vocabulary, category)]


def test_the_model_file_is_read_without_its_library(tmp_path: Path) -> None:
    vectors = meaning.read_safetensors(TINY_MODEL / "model.safetensors", "embeddings")
    assert vectors.shape == (27, 7) and vectors.dtype == np.float32

    header = json.dumps(
        {"embeddings": {"dtype": "F16", "shape": [1, 1], "data_offsets": [0, 2]}}
    ).encode()
    odd = tmp_path / "half.safetensors"
    odd.write_bytes(struct.pack("<Q", len(header)) + header + b"\x00\x00")
    with pytest.raises(ValueError, match="32-bit"):
        meaning.read_safetensors(odd, "embeddings")


def test_a_text_means_the_average_of_its_known_word_pieces() -> None:
    model = meaning.StaticModel(TINY_MODEL)

    zoning, planning, mixed, unknown, empty = model.encode(
        ["Zoning", "planning", "zoning zebra", "zebra", ""]
    )

    assert np.allclose(zoning, planning)
    assert np.allclose(mixed, planning)  # words the model doesn't know are skipped
    assert not unknown.any() and not empty.any()
    assert np.isclose(np.linalg.norm(zoning), 1.0)
    assert meaning.as_text("Ghosts--Minnesota") == "Ghosts -- Minnesota"


def test_preparing_a_snapshot_saves_compact_numbers_next_to_it(database: Path) -> None:
    folder = meaning.layer_dir(database)
    info = json.loads((folder / "info.json").read_text(encoding="utf-8"))

    assert folder == database.parent / "meaning" / "potion-base-8M"
    assert info["snapshot_date"] == "2026-01-01" and info["layer_version"] == 1
    assert info["model"] == "local copy of meaning-model" and info["notice"] == meaning.NOTICE
    groups = {(g["vocabulary"], g["category"]): g for g in info["groups"]}
    assert set(groups) == set(meaning.SCOPE)  # never names
    lcgft = groups["lcgft", "genre_form"]
    # 4 current LCGFT terms, then their 20 "used for" wordings
    assert (lcgft["headings"], lcgft["end"] - lcgft["start"]) == (4, 24)
    vectors = np.load(folder / "vectors.npy")
    assert vectors.dtype == np.int8 and vectors.shape == (info["wordings"], 7)
    assert sorted(p.name for p in (folder / "model").iterdir()) == sorted(meaning.MODEL_FILES)


def test_meaning_finds_headings_that_share_no_words_with_the_phrase(
    vocab: VocabDatabase, database: Path
) -> None:
    with VocabDatabase(database) as words_only:
        assert shortlist(words_only.search("zoning"), "lcsh", "topical") == []

    results = vocab.search("zoning", per_category=2)

    topics = [c for c in results if (c.vocabulary, c.category) == ("lcsh", "topical")]
    assert [(c.label, c.matched_on, c.rank) for c in topics] == [
        ("Planning", "meaning", 1),
        ("City planning", "meaning", 2),
    ]
    assert topics[0].score > 0
    maps = vocab.search("cartography")
    assert shortlist(maps, "lcgft", "genre_form")[0] == "Maps"


def test_a_heading_found_by_its_used_for_wording_says_which(vocab: VocabDatabase) -> None:
    found = [c for c in vocab.search("townscape") if c.uri == CIVIC_IMPROVEMENT]

    assert len(found) == 1
    assert found[0].matched_on == "meaning"
    assert found[0].matched_text in {"Civic betterment", "Betterment, Civic"}


def test_exact_matches_stay_first(vocab: VocabDatabase) -> None:
    topics = [
        c
        for c in vocab.search("City planning")
        if (c.vocabulary, c.category) == ("lcsh", "topical")
    ]

    assert (topics[0].label, topics[0].matched_on, topics[0].rank) == ("City planning", "exact", 1)
    assert [c.rank for c in topics] == list(range(1, len(topics) + 1))


def test_shortlists_meaning_search_doesnt_cover_are_word_searchs(
    vocab: VocabDatabase, database: Path
) -> None:
    with VocabDatabase(database) as words_only:
        before = words_only.search("rock music")
    after = vocab.search("rock music")

    def fast_topics(results: list[search.Candidate]) -> list[tuple[str, int]]:
        return [
            (c.uri, c.rank) for c in results if (c.vocabulary, c.category) == ("fast", "topical")
        ]

    assert fast_topics(after) == fast_topics(before) != []


def test_filters_and_shortlist_order_still_hold(vocab: VocabDatabase) -> None:
    only_genres = vocab.search("cartography", vocabularies={"lcgft"})
    assert {c.vocabulary for c in only_genres} == {"lcgft"}
    places = vocab.search("zoning", categories={"geographic"})
    assert {c.category for c in places} <= {"geographic"}
    results = vocab.search("zoning music maps")
    order = [search.shortlist_order(c.vocabulary, c.category) for c in results]
    assert order == sorted(order)
    assert vocab.search("zoning", per_category=0) == []
    assert vocab.search("   ") == []


def test_a_phrase_the_model_cant_read_gives_word_search_alone(
    vocab: VocabDatabase, database: Path
) -> None:
    with VocabDatabase(database) as words_only:
        before = [(c.uri, c.rank) for c in words_only.search("Chanchera")]

    assert [(c.uri, c.rank) for c in vocab.search("Chanchera")] == before != []


def test_the_models_license_notice_is_shown_when_meaning_search_is_on(
    vocab: VocabDatabase, database: Path
) -> None:
    assert meaning.NOTICE in vocab.notices()
    with VocabDatabase(database) as words_only:
        assert meaning.NOTICE not in words_only.notices()


def test_meaning_search_says_how_to_prepare_a_snapshot(tmp_path: Path, database: Path) -> None:
    bare = tmp_path / "vocab.sqlite"
    shutil.copyfile(database, bare)

    with pytest.raises(FileNotFoundError, match="python -m metablue_vocab.meaning"):
        VocabDatabase(bare, meaning=True)

    meaning.build(bare, TINY_MODEL, log=io.StringIO())
    info_file = meaning.layer_dir(bare) / "info.json"
    info = json.loads(info_file.read_text(encoding="utf-8"))
    info_file.write_text(json.dumps({**info, "snapshot_date": "2025-01-01"}), encoding="utf-8")
    with pytest.raises(ValueError, match="different snapshot"):
        VocabDatabase(bare, meaning=True)


def test_meaning_search_says_how_to_install_the_add_on(
    database: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(sys.modules, "metablue_vocab.meaning", None)
    monkeypatch.delattr(metablue_vocab, "meaning")

    with pytest.raises(ImportError, match=r"metablue-vocabulary\[meaning\]"):
        VocabDatabase(database, meaning=True)


class FakeResponse(io.BytesIO):
    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


def test_the_model_is_downloaded_once_and_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = {name: (TINY_MODEL / name).read_bytes() for name in meaning.MODEL_FILES}
    sums = {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
    monkeypatch.setattr(meaning, "MODEL_FILES", sums)
    asked: list[str] = []

    def fake_urlopen(url: str, timeout: float) -> FakeResponse:
        asked.append(url)
        return FakeResponse(files[url.rsplit("/", 1)[1]])

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    target = tmp_path / "model"

    meaning.download_model(target, log=io.StringIO())
    meaning.download_model(target, log=io.StringIO())  # already there and correct

    assert len(asked) == 3
    assert all(f"/resolve/{meaning.REVISION}/" in url for url in asked)
    assert (target / "tokenizer.json").read_bytes() == files["tokenizer.json"]

    monkeypatch.setattr(meaning, "MODEL_FILES", {**sums, "config.json": "0" * 64})
    with pytest.raises(ValueError, match="checksum"):
        meaning.download_model(tmp_path / "other", log=io.StringIO())
    assert not (tmp_path / "other" / "config.json").exists()


def test_preparing_without_a_model_folder_downloads_the_pinned_model(
    tmp_path: Path, database: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    copy = tmp_path / "vocab.sqlite"
    shutil.copyfile(database, copy)

    def fake_download(target: Path, log: io.StringIO) -> None:
        shutil.copytree(TINY_MODEL, target, dirs_exist_ok=True)

    monkeypatch.setattr(meaning, "download_model", fake_download)
    folder = meaning.build(copy, log=io.StringIO())

    info = json.loads((folder / "info.json").read_text(encoding="utf-8"))
    assert (info["model"], info["revision"]) == (meaning.MODEL, meaning.REVISION)


def test_the_commands_take_meaning_search(
    database: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    copy = tmp_path / "vocab.sqlite"
    shutil.copyfile(database, copy)
    assert meaning.main([str(copy), "--model-dir", str(TINY_MODEL)]) == 0
    assert "Prepared" in capsys.readouterr().out

    assert search.main([str(copy), "zoning", "--meaning"]) == 0
    printed = capsys.readouterr().out
    assert "meaning Planning" in printed and meaning.NOTICE in printed

    books = [
        {
            "id": "b1",
            "subjects": [{"kind": "topic", "subfields": [["a", "Planning"]]}],
            "phrases": {"model": ["zoning"]},
        }
    ]
    source = tmp_path / "recall-input.jsonl"
    source.write_text(json.dumps(books[0]) + "\n", encoding="utf-8")
    out = tmp_path / "recall.json"
    assert recall.main([str(copy), str(source), "--meaning", "--out", str(out)]) == 0
    saved = json.loads(out.read_text(encoding="utf-8"))
    assert saved["meaning"] is True
    assert saved["by_source"]["all"]["every kind"]["found"]["5"] == 1

    measured = tmp_path / "measure.json"
    measure.main([str(copy), "--sample", "3", "--meaning", "--out", str(measured)])
    report = json.loads(measured.read_text(encoding="utf-8"))
    assert report["meaning"] is True
    # Exact matches stay first, so every heading is still found first by its own label
    assert all(r["found_first"] == r["sampled"] > 0 for r in report["own_label"].values())
