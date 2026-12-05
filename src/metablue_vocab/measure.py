"""Check a snapshot against the spec's own-label and search-time targets.

    python -m metablue_vocab.measure DATABASE

It picks a fixed sample of current headings in each vocabulary (300 by default), searches
each by its own label and counts how many come first in their own shortlist. It times
every one of those searches. A heading's place in the sample comes from a fingerprint of
its identifier and the seed, so running it again checks the same headings, and a later
snapshot keeps the same sample except where headings were added or removed.

The results are printed and saved as JSON in a "measurements" folder next to the database,
with the snapshot date, so every snapshot is checked the same way and the numbers can be
compared. It exits with 1 if a target is missed.

Own-label retrieval is a floor, not a measure of search quality: it shows the build and the
exact-match step work. Whether search finds the headings catalogers would choose is
measured separately, as shortlist recall.
"""

import argparse
import hashlib
import heapq
import io
import json
import sqlite3
import statistics
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from metablue_vocab.search import VocabDatabase, shortlist_order

# The spec's targets (SPEC.md, "How we measure success").
SAMPLE_SIZE = 300
TIME_LIMIT = 0.5  # seconds
TIME_SHARE = 0.95  # of searches under the limit
SEED = 2026
_SLOWEST_KEPT = 10

# The headings search may suggest: current, and not LC's subdivision records.
_ELIGIBLE = """
SELECT uri, label, category FROM headings
WHERE vocabulary = ? AND status = 'current' AND form != 'subdivision'
"""


@dataclass
class Miss:
    uri: str
    label: str
    rank: int | None  # its place in its shortlist, or None if it wasn't there
    first_uri: str | None  # what came first instead
    first_label: str | None


@dataclass
class OwnLabel:
    sampled: int = 0
    found_first: int = 0
    misses: list[Miss] = field(default_factory=list)


@dataclass
class SearchTime:
    searches: int
    first_search: float  # the first search after opening, often slower (a cold cache)
    median: float
    p95: float
    p99: float
    slowest: float
    under_limit: int
    slowest_phrases: list[tuple[str, float]]


def sample_headings(path: Path, size: int, seed: int) -> dict[str, list[tuple[str, str, str]]]:
    """A fixed sample of (uri, label, category) from each vocabulary: the headings whose
    fingerprint (a SHA-256 of the seed and identifier) is lowest. That spreads the sample
    evenly, like a random one, without depending on the order headings were built in.
    """
    db = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        vocabularies = sorted(
            (row[0] for row in db.execute("SELECT DISTINCT vocabulary FROM headings")),
            key=lambda v: shortlist_order(v, ""),
        )
        samples = {}
        for vocabulary in vocabularies:
            eligible = db.execute(_ELIGIBLE, (vocabulary,)).fetchall()
            if eligible:
                samples[vocabulary] = heapq.nsmallest(
                    size,
                    eligible,
                    key=lambda row: hashlib.sha256(f"{seed}:{row[0]}".encode()).digest(),
                )
        return samples
    finally:
        db.close()


def percentile(sorted_times: list[float], share: float) -> float:
    """The time that this share of searches finished within (nearest rank)."""
    index = max(0, min(len(sorted_times) - 1, round(share * len(sorted_times)) - 1))
    return sorted_times[index]


def measure(
    path: Path, size: int = SAMPLE_SIZE, seed: int = SEED
) -> tuple[str, dict[str, OwnLabel], SearchTime]:
    """Search each sampled heading by its label. Returns the snapshot date, the own-label
    results for each vocabulary, and how long the searches took."""
    samples = sample_headings(path, size, seed)
    vocab = VocabDatabase(path)
    results: dict[str, OwnLabel] = {}
    timed: list[tuple[str, float]] = []
    try:
        for vocabulary, headings in samples.items():
            result = results.setdefault(vocabulary, OwnLabel())
            for uri, label, category in headings:
                start = time.perf_counter()
                hits = vocab.search(label)
                timed.append((label, time.perf_counter() - start))
                result.sampled += 1
                mine = next((hit for hit in hits if hit.uri == uri), None)
                if mine is not None and mine.rank == 1:
                    result.found_first += 1
                    continue
                first = next(
                    (
                        hit
                        for hit in hits
                        if (hit.vocabulary, hit.category, hit.rank) == (vocabulary, category, 1)
                    ),
                    None,
                )
                result.misses.append(
                    Miss(
                        uri,
                        label,
                        mine.rank if mine else None,
                        first.uri if first else None,
                        first.label if first else None,
                    )
                )
        snapshot_date = vocab.snapshot_date
    finally:
        vocab.close()

    times = sorted(seconds for _, seconds in timed)
    search_time = SearchTime(
        searches=len(times),
        first_search=timed[0][1] if timed else 0.0,
        median=statistics.median(times) if times else 0.0,
        p95=percentile(times, 0.95) if times else 0.0,
        p99=percentile(times, 0.99) if times else 0.0,
        slowest=times[-1] if times else 0.0,
        under_limit=sum(seconds < TIME_LIMIT for seconds in times),
        slowest_phrases=sorted(timed, key=lambda pair: -pair[1])[:_SLOWEST_KEPT],
    )
    return snapshot_date, results, search_time


def targets_met(results: dict[str, OwnLabel], search_time: SearchTime) -> dict[str, bool]:
    return {
        "own_label": all(r.found_first == r.sampled for r in results.values()),
        "search_time": search_time.under_limit >= TIME_SHARE * search_time.searches,
    }


def report(
    snapshot_date: str,
    results: dict[str, OwnLabel],
    search_time: SearchTime,
    size: int,
    seed: int,
) -> str:
    """The results in plain words."""
    lines = [
        f"Snapshot {snapshot_date}: up to {size} current headings sampled per vocabulary "
        f"(seed {seed})",
        "",
        "Own-label retrieval: each heading searched by its own label should come first",
    ]
    for vocabulary, result in results.items():
        lines.append(
            f"  {vocabulary.upper():6} {result.found_first} of {result.sampled} found first"
        )
        for miss in result.misses:
            where = f"came {miss.rank}" if miss.rank else "not in the results"
            instead = f'; first was "{miss.first_label}" {miss.first_uri}' if miss.first_uri else ""
            lines.append(f'    "{miss.label}" {miss.uri} {where}{instead}')
    share = search_time.under_limit / search_time.searches if search_time.searches else 0.0
    lines += [
        "",
        f"Search time over {search_time.searches} searches "
        f"(target: {TIME_SHARE:.0%} under {TIME_LIMIT} s)",
        f"  median {search_time.median:.2f} s, 95% within {search_time.p95:.2f} s, "
        f"99% within {search_time.p99:.2f} s, slowest {search_time.slowest:.2f} s",
        f"  {search_time.under_limit} of {search_time.searches} ({share:.1%}) "
        f"under {TIME_LIMIT} s; the first search took {search_time.first_search:.2f} s",
        "  Slowest:",
    ]
    for phrase, seconds in search_time.slowest_phrases[:5]:
        lines.append(f"    {seconds:.2f} s  {phrase}")
    met = targets_met(results, search_time)
    lines += [
        "",
        "Own-label target " + ("met" if met["own_label"] else "MISSED"),
        "Search-time target " + ("met" if met["search_time"] else "MISSED"),
    ]
    return "\n".join(lines)


def _package_version() -> str:
    try:
        return version("metablue-vocabulary")
    except PackageNotFoundError:  # pragma: no cover - only when run from a bare checkout
        return "unknown"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check a snapshot against the own-label and search-time targets."
    )
    parser.add_argument("database", type=Path)
    parser.add_argument("--sample", type=int, default=SAMPLE_SIZE, help="headings per vocabulary")
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument(
        "--out", type=Path, help="where to save the JSON (default: measurements/ by the database)"
    )
    args = parser.parse_args(argv)

    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles default to an older encoding
    measured = datetime.now().astimezone()
    snapshot_date, results, search_time = measure(args.database, args.sample, args.seed)
    print(report(snapshot_date, results, search_time, args.sample, args.seed))

    out = args.out or (
        args.database.parent / "measurements" / f"measure-{measured:%Y-%m-%d-%H%M%S}.json"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    met = targets_met(results, search_time)
    saved = {
        "measured": measured.isoformat(timespec="seconds"),
        "snapshot_date": snapshot_date,
        "database": args.database.name,
        "package_version": _package_version(),
        "sample_size": args.sample,
        "seed": args.seed,
        "targets": {
            "own_label": "every sampled heading found first",
            "search_time": f"{TIME_SHARE:.0%} under {TIME_LIMIT} s",
        },
        "targets_met": met,
        "own_label": {vocabulary: asdict(result) for vocabulary, result in results.items()},
        "search_time": asdict(search_time),
    }
    out.write_text(json.dumps(saved, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"\nSaved to {out}")
    return 0 if all(met.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
