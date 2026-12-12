"""Experiment for VOC #12: does meaning-based search find LC's headings that word search misses?

Not part of the package. It needs the "experiments" dependency group, which the package itself
never uses (ADR 0002, "How search works", step 3):

    uv run --group experiments python experiments/meaning_search.py vectors DATABASE \
        --model bge-small
    uv run --group experiments python experiments/meaning_search.py recall DATABASE INPUT \
        --model bge-small --arm combined
    uv run --group experiments python experiments/meaning_search.py speed DATABASE INPUT \
        --model bge-small --arm combined

"compare" takes the same arguments, plus --out CSV, and lists the headings an arm brings into
the top 5 or drops out of it. "recall" and "speed" also take --storage (float16 or int8: the
vectors as they'd be if saved in a smaller form) and --labels-only (no "used for" wordings).
"timing DATABASE --model M" times building vectors on a sample and checks they match saved
ones; bge-small-onnx is bge-small run by ONNX Runtime instead of PyTorch (ADR 0008).

**What is searched by meaning.** Current headings in the shortlists the recall check scores:
LCSH topics and places, LCGFT genre terms and FAST places. Each heading's own wording and
its "used for" wordings get a vector; a heading is as close as its closest wording. Names
are never included. Vectors are saved next to the database, under meaning/<model>/.

**Arms.**
- word: the package's own search (the Phase 1 result).
- meaning: meaning-based search alone, in the scored shortlists.
- combined: in each scored shortlist, exact and main-heading matches from word search stay
  first (ADR 0007); the rest are ordered by reciprocal rank fusion of the word and meaning
  ranks. Other shortlists are word search's, unchanged.
"""

import argparse
import io
import json
import sqlite3
import statistics
import sys
import time
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

import numpy as np

from metablue_vocab import recall
from metablue_vocab.search import Candidate, VocabDatabase, shortlist_order

MODELS = {
    "bge-small": "BAAI/bge-small-en-v1.5",
    "bge-small-onnx": "BAAI/bge-small-en-v1.5",  # the same model, run by ONNX Runtime
    "potion-8m": "minishlab/potion-base-8M",
}
# Models that read another model's saved vectors (checked by "timing" to match)
SHARES_VECTORS = {"bge-small-onnx": "bge-small"}
STORAGE = ("float32", "float16", "int8")
SCOPE = (
    ("lcsh", "topical"),
    ("lcsh", "geographic"),
    ("lcgft", "genre_form"),
    ("fast", "geographic"),
)
_RRF_K = 60
_TIERED = {"exact", "main", "replaced"}  # word-search matches kept first in "combined"
_BATCH = 512


class Encoder(Protocol):
    def __call__(self, texts: list[str]) -> np.ndarray: ...


def load_encoder(model: str) -> Encoder:
    """A function from texts to unit-length vectors."""
    name = MODELS[model]
    if model == "potion-8m":
        from model2vec import StaticModel

        static = StaticModel.from_pretrained(name)

        def encode_static(texts: list[str]) -> np.ndarray:
            vectors = np.asarray(static.encode(texts), dtype=np.float32)
            norms = np.linalg.norm(vectors, axis=1, keepdims=True)
            return vectors / np.maximum(norms, 1e-12)

        return encode_static

    if model == "bge-small-onnx":
        return _onnx_encoder(name)

    from sentence_transformers import SentenceTransformer

    transformer = SentenceTransformer(name, device="cpu")

    def encode_transformer(texts: list[str]) -> np.ndarray:
        # No query instruction: library-match measured that it cost 4 points with bge.
        return np.asarray(
            transformer.encode(
                texts, batch_size=_BATCH, normalize_embeddings=True, convert_to_numpy=True
            ),
            dtype=np.float32,
        )

    return encode_transformer


def _onnx_encoder(name: str) -> Encoder:
    """bge-small run by ONNX Runtime, with the model's own ONNX file and tokenizer. bge
    takes the first token's output as the meaning of the whole text."""
    import onnxruntime as ort
    from huggingface_hub import hf_hub_download
    from tokenizers import Tokenizer

    model_file = Path(hf_hub_download(name, "onnx/model.onnx"))
    tokenizer = Tokenizer.from_file(str(model_file.parent.parent / "tokenizer.json"))
    tokenizer.enable_truncation(512)
    tokenizer.enable_padding()
    session = ort.InferenceSession(str(model_file), providers=["CPUExecutionProvider"])
    inputs = {i.name for i in session.get_inputs()}

    def encode_onnx(texts: list[str]) -> np.ndarray:
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]))  # less padding
        vectors = np.zeros((len(texts), 0), dtype=np.float32)
        parts: list[np.ndarray] = []
        for offset in range(0, len(order), _BATCH):
            batch = tokenizer.encode_batch([texts[i] for i in order[offset : offset + _BATCH]])
            ids = np.array([e.ids for e in batch], dtype=np.int64)
            feeds = {
                "input_ids": ids,
                "attention_mask": np.array([e.attention_mask for e in batch], dtype=np.int64),
            }
            if "token_type_ids" in inputs:
                feeds["token_type_ids"] = np.zeros_like(ids)
            first = np.asarray(session.run(None, feeds)[0])[:, 0]
            parts.append(first / np.linalg.norm(first, axis=1, keepdims=True))
        if parts:
            vectors = np.empty((len(texts), parts[0].shape[1]), dtype=np.float32)
            vectors[order] = np.concatenate(parts)
        return vectors

    return encode_onnx


def as_text(wording: str) -> str:
    return wording.replace("--", " -- ")


def vector_dir(database: Path, model: str) -> Path:
    return database.parent / "meaning" / model


def wordings(database: Path) -> tuple[list[str], list[int], list[dict[str, Any]]]:
    """The texts to turn into vectors, the heading each belongs to, and where each scored
    shortlist's rows start and end. Each shortlist's headings come first, then its
    "used for" wordings."""
    db = sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)
    texts: list[str] = []
    ids: list[int] = []
    groups: list[dict[str, Any]] = []
    for vocabulary, category in SCOPE:
        start = len(ids)
        rows = db.execute(
            "SELECT id, label FROM headings WHERE vocabulary = ? AND category = ? "
            "AND status = 'current' AND form != 'subdivision' ORDER BY id",
            (vocabulary, category),
        ).fetchall()
        variants = db.execute(
            "SELECT h.id, v.label FROM variants v JOIN headings h ON h.id = v.heading_id "
            "WHERE h.vocabulary = ? AND h.category = ? AND h.status = 'current' "
            "AND h.form != 'subdivision' AND v.kind = 'used_for' ORDER BY h.id, v.id",
            (vocabulary, category),
        ).fetchall()
        for heading_id, label in [*rows, *variants]:
            ids.append(heading_id)
            texts.append(as_text(label))
        groups.append(
            {
                "vocabulary": vocabulary,
                "category": category,
                "start": start,
                "end": len(ids),
                "headings": len(rows),
                "wordings": len(rows) + len(variants),
            }
        )
    db.close()
    return texts, ids, groups


def build_vectors(database: Path, model: str) -> None:
    encode = load_encoder(model)
    texts, ids, groups = wordings(database)
    started = time.perf_counter()
    chunks = []
    step = 50_000
    for offset in range(0, len(texts), step):
        chunks.append(encode(texts[offset : offset + step]))
        done = min(offset + step, len(texts))
        print(f"  {done:,} of {len(texts):,} ({time.perf_counter() - started:.0f} s)", flush=True)
    vectors = np.concatenate(chunks)
    seconds = time.perf_counter() - started

    out = vector_dir(database, model)
    out.mkdir(parents=True, exist_ok=True)
    np.save(out / "vectors.npy", vectors)
    np.save(out / "heading_ids.npy", np.asarray(ids, dtype=np.int64))
    info = {
        "model": MODELS[model],
        "built": datetime.now().astimezone().isoformat(timespec="seconds"),
        "database": database.name,
        "dimensions": int(vectors.shape[1]),
        "wordings": len(texts),
        "seconds": round(seconds, 1),
        "groups": groups,
    }
    (out / "info.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    print(f"Saved {len(texts):,} vectors in {seconds:.0f} s to {out}")


def run_timing(database: Path, model: str, sample: int) -> None:
    """Time turning a random sample of the wordings into vectors, and estimate the whole
    build. Where the model's vectors are already saved (or another engine's for the same
    model), check that the new ones match them."""
    texts, _, _ = wordings(database)
    rows = np.random.default_rng(0).choice(len(texts), size=min(sample, len(texts)), replace=False)
    picked = [texts[int(i)] for i in rows]
    encode = load_encoder(model)
    encode(picked[:64])  # the first call loads things; don't time it
    started = time.perf_counter()
    vectors = encode(picked)
    seconds = time.perf_counter() - started
    rate = len(picked) / seconds
    print(
        f"{MODELS[model]} ({model}): {len(picked):,} wordings in {seconds:.1f} s, "
        f"{rate:,.0f} a second; all {len(texts):,} would take about "
        f"{len(texts) / rate / 60:.0f} minutes"
    )
    saved = vector_dir(database, SHARES_VECTORS.get(model, model)) / "vectors.npy"
    if saved.is_file():
        stored = np.load(saved, mmap_mode="r")[np.sort(rows)]
        fresh = vectors[np.argsort(rows)]
        agreement = np.sum(stored * fresh, axis=1)
        print(
            f"  against the saved vectors: lowest similarity {agreement.min():.6f}, "
            f"median {np.median(agreement):.6f} (1 means identical)"
        )


def compact(vectors: np.ndarray, storage: str) -> np.ndarray:
    """The vectors as they'd be after saving them in a smaller form and reading them back."""
    if storage == "float16":
        return vectors.astype(np.float16).astype(np.float32)
    if storage == "int8":
        # Each number is between -1 and 1, since the vectors have length 1
        return np.round(vectors * 127).astype(np.int8).astype(np.float32) / 127
    return vectors


def labels_only(info: dict[str, Any]) -> list[dict[str, Any]]:
    """Each shortlist's rows for its headings' own wordings, without "used for" ones."""
    return [{**group, "end": group["start"] + group["headings"]} for group in info["groups"]]


class MeaningVocab(VocabDatabase):
    """The package's database, with search replaced by one experiment arm."""

    def __init__(
        self,
        path: Path,
        model: str,
        arm: str,
        storage: str = "float32",
        own_wordings_only: bool = False,
    ) -> None:
        super().__init__(path)
        self.arm = arm
        folder = vector_dir(path, SHARES_VECTORS.get(model, model))
        self.info = json.loads((folder / "info.json").read_text(encoding="utf-8"))
        if own_wordings_only:
            self.info["groups"] = labels_only(self.info)
        self.vectors = compact(np.load(folder / "vectors.npy"), storage)
        self.heading_ids = np.load(folder / "heading_ids.npy")
        used = sum(g["end"] - g["start"] for g in self.info["groups"])
        width = {"float32": 4, "float16": 2, "int8": 1}[storage]
        self.stored_bytes = used * self.vectors.shape[1] * width
        self.encode = load_encoder(model)
        self.rows: dict[int, sqlite3.Row] = {}
        for group in self.info["groups"]:
            for row in self._db.execute(
                "SELECT id, uri, vocabulary, category, label, usage_wc FROM headings "
                "WHERE vocabulary = ? AND category = ? AND status = 'current' "
                "AND form != 'subdivision'",
                (group["vocabulary"], group["category"]),
            ):
                self.rows[row["id"]] = row
        self.uri_ids = {row["uri"]: heading_id for heading_id, row in self.rows.items()}

    def by_meaning(self, phrase: str, depth: int) -> dict[tuple[str, str], list[int]]:
        """Each scored shortlist's closest headings by meaning, best first."""
        query = self.encode([as_text(phrase)])[0]
        found: dict[tuple[str, str], list[int]] = {}
        for group in self.info["groups"]:
            start, end = group["start"], group["end"]
            similarity = self.vectors[start:end] @ query
            # Several wordings can belong to one heading, so look a little deeper.
            reach = min(len(similarity), depth * 8)
            top = np.argpartition(-similarity, reach - 1)[:reach]
            top = top[np.argsort(-similarity[top])]
            ids: list[int] = []
            for index in top:
                heading_id = int(self.heading_ids[start + index])
                if heading_id not in ids:
                    ids.append(heading_id)
                if len(ids) == depth:
                    break
            found[group["vocabulary"], group["category"]] = ids
        return found

    def search(
        self,
        phrase: str,
        per_category: int = 5,
        categories: set[str] | None = None,
        vocabularies: set[str] | None = None,
    ) -> list[Candidate]:
        if self.arm == "word":
            return super().search(phrase, per_category, categories, vocabularies)
        meaning = self.by_meaning(phrase, per_category)
        word = super().search(phrase, per_category, categories, vocabularies)
        if self.arm == "meaning":
            return self._candidates(meaning, {}, per_category)
        results = [c for c in word if (c.vocabulary, c.category) not in meaning]
        by_group: dict[tuple[str, str], list[Candidate]] = {}
        for candidate in word:
            by_group.setdefault((candidate.vocabulary, candidate.category), []).append(candidate)
        merged: dict[tuple[str, str], list[int]] = {}
        uri_ids = self.uri_ids
        for group, meaning_ids in meaning.items():
            word_ranks = {
                uri_ids[c.uri]: c.rank for c in by_group.get(group, []) if c.uri in uri_ids
            }
            tiered = {uri_ids[c.uri] for c in by_group.get(group, []) if c.matched_on in _TIERED}
            scores: dict[int, float] = {}
            for heading_id, rank in word_ranks.items():
                scores[heading_id] = 1 / (_RRF_K + rank)
            for rank, heading_id in enumerate(meaning_ids, start=1):
                scores[heading_id] = scores.get(heading_id, 0.0) + 1 / (_RRF_K + rank)
            merged[group] = sorted(
                scores, key=lambda h: (h not in tiered, -scores[h], word_ranks.get(h, 99), h)
            )[:per_category]
        results += self._candidates(merged, matched_by_uri(by_group), per_category)
        results.sort(key=lambda c: (shortlist_order(c.vocabulary, c.category), c.rank))
        return results

    def _candidates(
        self,
        ordered: dict[tuple[str, str], list[int]],
        matched: dict[str, str],
        per_category: int,
    ) -> list[Candidate]:
        results: list[Candidate] = []
        for ids in ordered.values():
            for rank, heading_id in enumerate(ids[:per_category], start=1):
                row = self.rows[heading_id]
                results.append(
                    Candidate(
                        row["uri"],
                        row["vocabulary"],
                        row["category"],
                        row["label"],
                        matched.get(row["uri"], "meaning"),
                        row["label"],
                        0.0,
                        row["usage_wc"],
                        rank,
                    )
                )
        return results


def matched_by_uri(by_group: dict[tuple[str, str], list[Candidate]]) -> dict[str, str]:
    """How word search matched each heading it found, by URI."""
    return {c.uri: c.matched_on for group in by_group.values() for c in group}


def run_compare(database: Path, source: Path, model: str, arm: str, out: Path) -> None:
    """Which of LC's headings an arm brings into the top 5, or drops out of it, against
    word search, with every phrase pooled. Saved as a CSV for reading by hand."""
    import csv

    vocab = MeaningVocab(database, model, "word")
    rows: list[dict[str, Any]] = []
    try:
        seen: dict[str, dict[str, dict[str, int]]] = {"word": {}, arm: {}}
        for book in recall.read_books(source):
            phrases = [p for group in book["phrases"].values() for p in group]
            targets = {}
            for subject in book["subjects"]:
                target = recall.match(vocab, book["id"], subject)
                if target is not None:
                    targets.setdefault(target.uri, target)
            ranks = {}
            for name in ("word", arm):
                vocab.arm = name
                ranks[name] = recall.best_ranks(vocab, phrases, seen[name])
            for target in targets.values():
                before = ranks["word"].get(target.uri)
                after = ranks[arm].get(target.uri)
                was = before is not None and before <= recall.DEPTHS[0]
                now = after is not None and after <= recall.DEPTHS[0]
                if was != now:
                    rows.append(
                        {
                            "change": "gained" if now else "lost",
                            "book": book["id"],
                            "kind": target.kind,
                            "heading": target.wording,
                            "word_rank": before,
                            f"{arm}_rank": after,
                            "phrases": " | ".join(phrases),
                        }
                    )
    finally:
        vocab.close()
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]) if rows else ["change"])
        writer.writeheader()
        writer.writerows(rows)
    gained = [r for r in rows if r["change"] == "gained"]
    print(f"{arm} ({MODELS[model]}) against word search, top {recall.DEPTHS[0]}, pooled:")
    print(f"  gained {len(gained)}, lost {len(rows) - len(gained)}. Saved {out}")
    for row in rows[:40]:
        print(
            f"  {row['change']:6} {row['kind']:5} {row['heading']} "
            f"(word {row['word_rank']}, {arm} {row[f'{arm}_rank']})"
        )


def variant_name(model: str, arm: str, storage: str, own_only: bool) -> str:
    return "-".join([model, arm, storage, *(["labels-only"] if own_only else [])])


def run_recall(
    database: Path, source: Path, model: str, arm: str, storage: str, own_only: bool
) -> None:
    measured = datetime.now().astimezone()
    vocab = MeaningVocab(database, model, arm, storage, own_only)
    stored_bytes = vocab.stored_bytes
    try:
        result = recall.measure(vocab, recall.read_books(source))
    finally:
        vocab.close()
    name = variant_name(model, arm, storage, own_only)
    print(f"{name}: model {MODELS[model]}, vectors {stored_bytes / 1e9:.2f} GB as stored")
    print(recall.report(result))
    out = database.parent / "measurements" / f"meaning-{name}-{measured:%Y-%m-%d-%H%M%S}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    saved = {
        "measured": measured.isoformat(timespec="seconds"),
        "database": database.name,
        "input": source.name,
        "model": MODELS[model],
        "arm": arm,
        "storage": storage,
        "labels_only": own_only,
        "stored_bytes": stored_bytes,
        "depths": list(recall.DEPTHS),
        **asdict(result),
    }
    out.write_text(json.dumps(saved, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"\nSaved {out}")


def run_speed(
    database: Path,
    source: Path,
    model: str,
    arm: str,
    storage: str,
    own_only: bool,
    sample: int,
) -> None:
    """Time searches of the recall input's phrases, as the recall check runs them."""
    phrases: list[str] = []
    for book in recall.read_books(source):
        for group in book["phrases"].values():
            phrases += [p for p in group if p not in phrases]
    phrases = phrases[:sample]
    vocab = MeaningVocab(database, model, arm, storage, own_only)
    try:
        times = []
        for phrase in phrases:
            started = time.perf_counter()
            vocab.search(phrase, per_category=5)
            times.append(time.perf_counter() - started)
    finally:
        vocab.close()
    under = sum(t < 0.5 for t in times)
    print(
        f"{variant_name(model, arm, storage, own_only)}: {len(times)} phrases, "
        f"{under / len(times):.1%} under 0.5 s, median {statistics.median(times):.3f} s, "
        f"slowest {max(times):.3f} s"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    vectors = commands.add_parser("vectors", help="build the vectors for one model")
    vectors.add_argument("database", type=Path)
    vectors.add_argument("--model", choices=MODELS, required=True)
    timing = commands.add_parser("timing", help="time building vectors on a sample")
    timing.add_argument("database", type=Path)
    timing.add_argument("--model", choices=MODELS, required=True)
    timing.add_argument("--sample", type=int, default=20_000)
    for name in ("recall", "speed", "compare"):
        command = commands.add_parser(name)
        command.add_argument("database", type=Path)
        command.add_argument("input", type=Path)
        command.add_argument("--model", choices=MODELS, required=True)
        command.add_argument("--arm", choices=("word", "meaning", "combined"), required=True)
        if name != "compare":
            command.add_argument("--storage", choices=STORAGE, default="float32")
            command.add_argument("--labels-only", action="store_true")
        if name == "speed":
            command.add_argument("--sample", type=int, default=300)
        if name == "compare":
            command.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    if args.command == "vectors":
        build_vectors(args.database, args.model)
    elif args.command == "timing":
        run_timing(args.database, args.model, args.sample)
    elif args.command == "recall":
        run_recall(args.database, args.input, args.model, args.arm, args.storage, args.labels_only)
    elif args.command == "compare":
        run_compare(args.database, args.input, args.model, args.arm, args.out)
    else:
        run_speed(
            args.database,
            args.input,
            args.model,
            args.arm,
            args.storage,
            args.labels_only,
            args.sample,
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
