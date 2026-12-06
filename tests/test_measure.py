import io
import json
import shutil
import sqlite3
from pathlib import Path

import pytest

from metablue_vocab import build
from metablue_vocab.measure import (
    TIMED,
    TOPIC_PHRASES,
    measure,
    percentile,
    sample_headings,
    summarize,
)
from metablue_vocab.measure import main as measure_main

FIXTURES = Path(__file__).parent / "fixtures"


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


def test_each_sampled_heading_is_found_first_by_its_own_label(database: Path) -> None:
    snapshot_date, results, search_times = measure(database, size=8)

    assert snapshot_date == "2026-01-01"
    assert list(results) == ["lcsh", "lcgft", "fast"]
    for result in results.values():
        assert result.sampled > 0
        assert result.found_first == result.sampled
        assert result.misses == []
    assert search_times["headings"].searches == sum(r.sampled for r in results.values())


def test_the_topic_phrases_are_timed_cold_then_warm(database: Path) -> None:
    _, _, search_times = measure(database, size=2)

    assert list(search_times) == list(TIMED)
    for key in ("phrases_cold", "phrases_warm"):
        assert search_times[key].searches == len(TOPIC_PHRASES) == 40
        assert {phrase for phrase, _ in search_times[key].slowest_phrases} <= set(TOPIC_PHRASES)
    for search_time in search_times.values():
        assert search_time.median <= search_time.p95 <= search_time.p99 <= search_time.slowest


def test_a_summary_keeps_the_first_and_slowest_searches() -> None:
    summary = summarize([("first", 0.2), ("slow", 0.9), ("quick", 0.1)])

    assert (summary.searches, summary.first_search, summary.slowest) == (3, 0.2, 0.9)
    assert summary.under_limit == 2
    assert summary.slowest_phrases[0] == ("slow", 0.9)
    assert summarize([]).searches == 0


def test_the_sample_is_the_same_every_time_and_skips_what_search_never_suggests(
    database: Path,
) -> None:
    first = sample_headings(database, 8, seed=1)
    again = sample_headings(database, 8, seed=1)
    other_seed = sample_headings(database, 8, seed=2)

    assert first == again
    assert first != other_seed
    db = sqlite3.connect(database)
    for headings in first.values():
        for uri, _label, _category in headings:
            status, form = db.execute(
                "SELECT status, form FROM headings WHERE uri = ?", (uri,)
            ).fetchone()
            assert status == "current" and form != "subdivision"
    db.close()


def test_a_heading_that_isnt_first_is_reported_with_what_came_first(
    database: Path, tmp_path: Path
) -> None:
    broken = tmp_path / "vocab.sqlite"
    shutil.copy(database, broken)
    uri = "http://id.loc.gov/authorities/genreForms/gf2010025067"
    db = sqlite3.connect(broken)
    heading_id, label = db.execute(
        "SELECT id, label FROM headings WHERE uri = ?", (uri,)
    ).fetchone()
    # Break its exact match and take its label out of word search, as a faulty build might.
    db.execute("UPDATE headings SET label_key = 'broken' WHERE id = ?", (heading_id,))
    db.execute(
        "INSERT INTO heading_fts (heading_fts, rowid, label) VALUES ('delete', ?, ?)",
        (heading_id, label),
    )
    db.commit()
    db.close()

    _, results, _ = measure(broken, size=10_000)  # every heading in the test records

    lcgft = results["lcgft"]
    assert lcgft.found_first == lcgft.sampled - 1
    [miss] = lcgft.misses
    # Its alternate forms still find it, but a broader heading now comes first.
    assert (miss.uri, miss.label, miss.rank) == (uri, "Gravity anomaly maps", 2)
    assert (miss.first_label, miss.first_uri) == (
        "Maps",
        "http://id.loc.gov/authorities/genreForms/gf2011026387",
    )


def test_the_command_saves_results_with_the_snapshot_date(
    database: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "result.json"

    assert measure_main([str(database), "--sample", "4", "--out", str(out)]) == 0

    saved = json.loads(out.read_text(encoding="utf-8"))
    assert saved["snapshot_date"] == "2026-01-01"
    assert (saved["sample_size"], saved["seed"]) == (4, 2026)
    assert saved["targets_met"] == {"own_label": True, "search_time": True}
    assert saved["own_label"]["lcgft"]["found_first"] == saved["own_label"]["lcgft"]["sampled"]
    assert list(saved["search_time"]) == ["phrases_cold", "phrases_warm", "headings"]
    printed = capsys.readouterr().out
    assert "Topic phrases, cold:" in printed
    assert "Snapshot 2026-01-01" in printed
    assert "LCGFT" in printed
    assert "Own-label target met" in printed


def test_by_default_results_go_next_to_the_database(database: Path, tmp_path: Path) -> None:
    copy = tmp_path / "snapshot" / "vocab.sqlite"
    copy.parent.mkdir()
    shutil.copy(database, copy)

    measure_main([str(copy), "--sample", "2"])

    saved = list((copy.parent / "measurements").glob("measure-*.json"))
    assert len(saved) == 1


def test_a_missed_target_is_reported_and_fails_the_command(
    database: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    broken = tmp_path / "vocab.sqlite"
    shutil.copy(database, broken)
    db = sqlite3.connect(broken)
    db.execute("UPDATE headings SET label_key = 'broken'")
    db.execute("INSERT INTO heading_fts (heading_fts) VALUES ('delete-all')")
    db.execute("INSERT INTO variant_fts (variant_fts) VALUES ('delete-all')")
    db.commit()
    db.close()

    assert measure_main([str(broken), "--sample", "2", "--out", str(tmp_path / "r.json")]) == 1

    printed = capsys.readouterr().out
    assert "Own-label target MISSED" in printed
    assert "not in the results" in printed


def test_percentiles_use_the_nearest_rank() -> None:
    times = [float(n) for n in range(1, 101)]

    assert percentile(times, 0.95) == 95.0
    assert percentile(times, 0.5) == 50.0
    assert percentile([0.3], 0.99) == 0.3
