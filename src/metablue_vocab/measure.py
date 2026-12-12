"""Check a snapshot against the spec's own-label and search-time targets.

    python -m metablue_vocab.measure DATABASE

It picks a fixed sample of current headings in each vocabulary (300 by default), searches
each by its own label and counts how many come first in their own shortlist. It times
every one of those searches. It also times a fixed list of 40 topic phrases, once just
after opening the database (cold) and once more (warm). A heading's place in the sample
comes from a fingerprint of its identifier and the seed, so running it again checks the
same headings, and a later snapshot keeps the same sample except where headings were
added or removed.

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

# Topic phrases of the kind a harness pulls from a book, as used for ADR 0005. Timed cold,
# the first time each is searched after opening the database, and warm, searched again.
# Cold here means SQLite's own cache is empty; the computer may still hold the file in
# memory from earlier use, so the first search after a restart can be slower.
TOPIC_PHRASES = (
    "urban planning",
    "rock music",
    "women in science",
    "Civil War nursing",
    "logging history Pacific Northwest",
    "graphic novels",
    "jazz musicians",
    "climate change adaptation",
    "Oregon Trail",
    "Japanese Americans internment",
    "cookbooks",
    "detective fiction",
    "Paris (France)",
    "immigration policy United States",
    "children's picture books",
    "medieval architecture",
    "artificial intelligence ethics",
    "Shakespeare criticism",
    "coal mining Appalachia",
    "folk songs",
    "World War 1939-1945",
    "public libraries",
    "bird watching",
    "science fiction films",
    "African American women authors",
    "renewable energy",
    "Mexico history revolution",
    "maps",
    "poetry anthologies",
    "Buddhism Japan",
    "watersheds Oregon",
    "domestic architecture English influences",
    "horror comics",
    "mental health services",
    "baseball history",
    "quilting",
    "Navajo Indians",
    "opera",
    "dinosaurs juvenile literature",
    "economic history Great Britain",
)
# What each set of timed searches is called, in the report and the saved results.
TIMED = {
    "phrases_cold": "Topic phrases, cold",
    "phrases_warm": "Topic phrases, warm",
    "headings": "Sampled headings, by their own labels",
}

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
    first_search: float  # the first of these searches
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


def summarize(timed: list[tuple[str, float]]) -> SearchTime:
    """How long a set of searches took, from (phrase, seconds) in the order they ran."""
    times = sorted(seconds for _, seconds in timed)
    return SearchTime(
        searches=len(times),
        first_search=timed[0][1] if timed else 0.0,
        median=statistics.median(times) if times else 0.0,
        p95=percentile(times, 0.95) if times else 0.0,
        p99=percentile(times, 0.99) if times else 0.0,
        slowest=times[-1] if times else 0.0,
        under_limit=sum(seconds < TIME_LIMIT for seconds in times),
        slowest_phrases=sorted(timed, key=lambda pair: -pair[1])[:_SLOWEST_KEPT],
    )


def _timed_searches(vocab: VocabDatabase, phrases: tuple[str, ...]) -> list[tuple[str, float]]:
    timed = []
    for phrase in phrases:
        start = time.perf_counter()
        vocab.search(phrase)
        timed.append((phrase, time.perf_counter() - start))
    return timed


def measure(
    path: Path, size: int = SAMPLE_SIZE, seed: int = SEED, meaning: bool = False
) -> tuple[str, dict[str, OwnLabel], dict[str, SearchTime]]:
    """Time the topic phrases cold and warm, then search each sampled heading by its
    label, with meaning search added if asked (ADR 0008). Returns the snapshot date, the
    own-label results for each vocabulary, and how long each set of searches took (keyed
    as in TIMED)."""
    samples = sample_headings(path, size, seed)
    vocab = VocabDatabase(path, meaning=meaning)
    results: dict[str, OwnLabel] = {}
    timed: list[tuple[str, float]] = []
    try:
        cold = _timed_searches(vocab, TOPIC_PHRASES)
        warm = _timed_searches(vocab, TOPIC_PHRASES)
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

    search_times = {
        "phrases_cold": summarize(cold),
        "phrases_warm": summarize(warm),
        "headings": summarize(timed),
    }
    return snapshot_date, results, search_times


def targets_met(
    results: dict[str, OwnLabel], search_times: dict[str, SearchTime]
) -> dict[str, bool]:
    """The search-time target has to be met by every set of searches, cold and warm."""
    return {
        "own_label": all(r.found_first == r.sampled for r in results.values()),
        "search_time": all(t.under_limit >= TIME_SHARE * t.searches for t in search_times.values()),
    }


def report(
    snapshot_date: str,
    results: dict[str, OwnLabel],
    search_times: dict[str, SearchTime],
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
    lines += ["", f"Search time (target: {TIME_SHARE:.0%} under {TIME_LIMIT} s in each set)"]
    for key, search_time in search_times.items():
        share = search_time.under_limit / search_time.searches if search_time.searches else 0.0
        lines += [
            f"  {TIMED[key]}: {search_time.under_limit} of {search_time.searches} "
            f"({share:.1%}) under {TIME_LIMIT} s",
            f"    median {search_time.median:.2f} s, 95% within {search_time.p95:.2f} s, "
            f"99% within {search_time.p99:.2f} s, slowest {search_time.slowest:.2f} s; "
            f"the first took {search_time.first_search:.2f} s",
            "    Slowest:",
        ]
        for phrase, seconds in search_time.slowest_phrases[:3]:
            lines.append(f"      {seconds:.2f} s  {phrase}")
    met = targets_met(results, search_times)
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
        "--meaning", action="store_true", help="search with meaning search added (ADR 0008)"
    )
    parser.add_argument(
        "--out", type=Path, help="where to save the JSON (default: measurements/ by the database)"
    )
    args = parser.parse_args(argv)

    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles default to an older encoding
    measured = datetime.now().astimezone()
    snapshot_date, results, search_times = measure(
        args.database, args.sample, args.seed, args.meaning
    )
    print(report(snapshot_date, results, search_times, args.sample, args.seed))

    out = args.out or (
        args.database.parent / "measurements" / f"measure-{measured:%Y-%m-%d-%H%M%S}.json"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    met = targets_met(results, search_times)
    saved = {
        "measured": measured.isoformat(timespec="seconds"),
        "snapshot_date": snapshot_date,
        "database": args.database.name,
        "package_version": _package_version(),
        "sample_size": args.sample,
        "seed": args.seed,
        "meaning": args.meaning,
        "targets": {
            "own_label": "every sampled heading found first",
            "search_time": f"{TIME_SHARE:.0%} under {TIME_LIMIT} s in each set of searches",
        },
        "targets_met": met,
        "own_label": {vocabulary: asdict(result) for vocabulary, result in results.items()},
        "search_time": {key: asdict(t) for key, t in search_times.items()},
    }
    out.write_text(json.dumps(saved, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"\nSaved to {out}")
    return 0 if all(met.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
