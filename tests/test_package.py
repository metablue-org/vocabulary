"""The interface other tools depend on: what they import, and the version they pin."""

import io
import sqlite3
import tomllib
from pathlib import Path

import pytest

import metablue_vocab
from metablue_vocab import SCHEMA_VERSION, Candidate, VocabDatabase, build

ROOT = Path(__file__).parent.parent
FIXTURES = Path(__file__).parent / "fixtures"


def test_the_version_is_the_one_in_pyproject() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))

    assert metablue_vocab.__version__ == project["project"]["version"]


def test_everything_documented_can_be_imported_from_the_package() -> None:
    assert set(metablue_vocab.__all__) == {
        "CATEGORY_ORDER",
        "SCHEMA_VERSION",
        "VOCABULARY_ORDER",
        "Candidate",
        "VocabDatabase",
        "__version__",
    }
    assert SCHEMA_VERSION == 4
    assert {"uri", "vocabulary", "category", "label", "matched_on", "rank"} <= set(
        Candidate.__dataclass_fields__
    )


def test_type_checkers_can_read_the_packages_types() -> None:
    assert (Path(metablue_vocab.__file__).parent / "py.typed").is_file()


def test_a_with_block_closes_the_database(tmp_path: Path) -> None:
    path = build.build(
        build.find_fast_files(FIXTURES),
        FIXTURES / "lcc-outline.txt",
        tmp_path / "vocab.sqlite",
        "2026-01-01",
        log=io.StringIO(),
    )

    with VocabDatabase(path) as vocab:
        assert vocab.search("Rock music")[0].label == "Rock music"

    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        vocab.search("Rock music")
