"""Meaning-based search: an optional add-on (ADR 0008).

    pip install "metablue-vocabulary[meaning]"
    python -m metablue_vocab.meaning DATABASE

A small model turns each heading's wording, and each phrase searched, into a list of numbers
that captures its meaning, so search can find headings worded differently from the phrase
("Rich people" for "wealth"). This module prepares those numbers for a snapshot and finds the
closest headings to a phrase. `VocabDatabase(path, meaning=True)` mixes them into search.

**The model** is potion-base-8M by Minish Lab (MIT License): a "static" model, one vector per
word piece, so a wording's meaning is the average of its pieces' vectors. It is downloaded
once, pinned to one version and checked against known checksums, then used offline. The
method is reproduced here with numpy and the tokenizers library, and gives the same numbers
as the model's own library (checked on 20,000 wordings, 2026-12-09).

**What is covered:** current headings in LCSH topics and places, LCGFT genre terms and FAST
places, by their own wording and their "used for" wordings. Never names (ADR 0002).

**The prepared numbers** live in a folder next to the snapshot (meaning/potion-base-8M),
stored as one byte per number (0.29 GB for the 2026-12-03 snapshot), and are held at full
size in memory while searching (about 1.15 GB).
"""

import argparse
import hashlib
import json
import shutil
import sqlite3
import struct
import sys
import time
import urllib.request
from collections.abc import Iterable, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any, TextIO

import numpy as np
from numpy.typing import NDArray
from tokenizers import Tokenizer

MODEL = "minishlab/potion-base-8M"
REVISION = "bf8b056651a2c21b8d2565580b8569da283cab23"
# Checksums of the pinned version's files. model.safetensors matches the one Hugging Face
# lists for that version.
MODEL_FILES = {
    "config.json": "2a6ac0e9aaa356a68a5688070db78fc3a464fefe85d2f06a1905ce3718687553",
    "tokenizer.json": "e67e803f624fb4d67dea1c730d06e1067e1b14d830e2c2202569e3ef0f70bb50",
    "model.safetensors": "f65d0f325faadc1e121c319e2faa41170d3fa07d8c89abd48ca5358d9a223de2",
}
NOTICE = (
    "Meaning-based search uses potion-base-8M by Minish Lab "
    "(https://huggingface.co/minishlab/potion-base-8M), under the MIT License."
)
FOLDER = Path("meaning") / "potion-base-8M"
# Bump when the folder's layout changes, so search refuses files it doesn't understand.
LAYER_VERSION = 1
# The shortlists meaning search covers: (vocabulary, category)
SCOPE = (
    ("lcsh", "topical"),
    ("lcsh", "geographic"),
    ("lcgft", "genre_form"),
    ("fast", "geographic"),
)
_MAX_TOKENS = 512
_CHUNK = 20_000  # wordings turned into numbers at a time, to keep memory down
_SCALE = 127  # numbers between -1 and 1 are stored as whole numbers from -127 to 127
_REACH = 8  # several wordings can belong to one heading, so look this many times deeper

Vectors = NDArray[np.float32]


def read_safetensors(path: Path, name: str) -> Vectors:
    """One table of 32-bit numbers from a .safetensors file: an 8-byte header length, a JSON
    header saying where each table is, then the tables."""
    raw = path.read_bytes()
    (length,) = struct.unpack("<Q", raw[:8])
    entry = json.loads(raw[8 : 8 + length])[name]
    if entry["dtype"] != "F32":
        raise ValueError(f"{path}: expected 32-bit numbers in {name}, found {entry['dtype']}")
    start, end = (8 + length + offset for offset in entry["data_offsets"])
    rows, columns = entry["shape"]
    return np.frombuffer(raw[start:end], dtype="<f4").reshape(rows, columns).astype(np.float32)


class StaticModel:
    """A static model: each word piece has a vector, and a text means the average of its
    pieces' vectors, scaled to length 1. Pieces the model doesn't know are skipped."""

    def __init__(self, folder: Path) -> None:
        self.tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.unknown = self.tokenizer.token_to_id("[UNK]")
        self.vectors = read_safetensors(folder / "model.safetensors", "embeddings")

    def encode(self, texts: Sequence[str]) -> Vectors:
        out = np.zeros((len(texts), self.vectors.shape[1]), dtype=np.float32)
        pieces: list[int] = []
        rows: list[int] = []
        starts: list[int] = []
        counts: list[int] = []
        encoded = self.tokenizer.encode_batch(list(texts), add_special_tokens=False)
        for row, encoding in enumerate(encoded):
            ids = [i for i in encoding.ids if i != self.unknown][:_MAX_TOKENS]
            if ids:
                rows.append(row)
                starts.append(len(pieces))
                counts.append(len(ids))
                pieces.extend(ids)
        if rows:
            sums = np.add.reduceat(self.vectors[pieces], starts, axis=0)
            means = sums / np.asarray(counts, dtype=np.float32)[:, None]
            norms = np.linalg.norm(means, axis=1, keepdims=True)
            out[rows] = means / np.where(norms > 0, norms, 1)
        return out


def layer_dir(database: Path) -> Path:
    return database.parent / FOLDER


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def download_model(target: Path, log: TextIO | None = None) -> None:
    """Download the pinned model's files into target, unless they're already there, and
    refuse any file whose checksum doesn't match."""
    target.mkdir(parents=True, exist_ok=True)
    for name, digest in MODEL_FILES.items():
        path = target / name
        if path.is_file() and _sha256(path) == digest:
            continue
        url = f"https://huggingface.co/{MODEL}/resolve/{REVISION}/{name}"
        print(f"Downloading {url}", file=log or sys.stdout)
        with urllib.request.urlopen(url, timeout=120) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"{url} didn't match its expected checksum; nothing was saved")
        path.write_bytes(data)


def _wordings(
    db: sqlite3.Connection,
) -> tuple[list[str], list[int], list[int], list[dict[str, Any]]]:
    """The texts to turn into numbers, each one's heading and "used for" wording (-1 for
    the heading's own wording), and where each shortlist's rows start and end. Each
    shortlist's headings come first, then its "used for" wordings."""
    texts: list[str] = []
    heading_ids: list[int] = []
    variant_ids: list[int] = []
    groups: list[dict[str, Any]] = []
    for vocabulary, category in SCOPE:
        start = len(texts)
        headings = db.execute(
            "SELECT id, -1, label FROM headings WHERE vocabulary = ? AND category = ? "
            "AND status = 'current' AND form != 'subdivision' ORDER BY id",
            (vocabulary, category),
        ).fetchall()
        variants = db.execute(
            "SELECT h.id, v.id, v.label FROM variants v JOIN headings h ON h.id = v.heading_id "
            "WHERE h.vocabulary = ? AND h.category = ? AND h.status = 'current' "
            "AND h.form != 'subdivision' AND v.kind = 'used_for' ORDER BY h.id, v.id",
            (vocabulary, category),
        ).fetchall()
        for heading_id, variant_id, label in [*headings, *variants]:
            heading_ids.append(heading_id)
            variant_ids.append(variant_id)
            texts.append(as_text(label))
        groups.append(
            {
                "vocabulary": vocabulary,
                "category": category,
                "start": start,
                "end": len(texts),
                "headings": len(headings),
            }
        )
    return texts, heading_ids, variant_ids, groups


def as_text(wording: str) -> str:
    """Spaces around LC's double dashes, so "Ghosts--Minnesota" reads as two parts."""
    return wording.replace("--", " -- ")


def build(database: Path, model_dir: Path | None = None, log: TextIO | None = None) -> Path:
    """Prepare the numbers for one snapshot, in a folder next to it, and return the folder.

    The model is downloaded unless model_dir points to its files (as the tests do).
    """
    folder = layer_dir(database)
    model_folder = folder / "model"
    if model_dir is None:
        download_model(model_folder, log)
        source = {"model": MODEL, "revision": REVISION}
    else:
        model_folder.mkdir(parents=True, exist_ok=True)
        for name in MODEL_FILES:
            shutil.copyfile(model_dir / name, model_folder / name)
        source = {"model": f"local copy of {model_dir.name}", "revision": "local"}
    model = StaticModel(model_folder)

    db = sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)
    try:
        snapshot_date = db.execute(
            "SELECT value FROM snapshot WHERE key = 'snapshot_date'"
        ).fetchone()[0]
        texts, heading_ids, variant_ids, groups = _wordings(db)
    finally:
        db.close()

    started = time.perf_counter()
    stored = np.empty((len(texts), model.vectors.shape[1]), dtype=np.int8)
    for offset in range(0, len(texts), _CHUNK):
        vectors = model.encode(texts[offset : offset + _CHUNK])
        stored[offset : offset + len(vectors)] = np.round(vectors * _SCALE).astype(np.int8)
    seconds = time.perf_counter() - started

    np.save(folder / "vectors.npy", stored)
    np.save(folder / "heading_ids.npy", np.asarray(heading_ids, dtype=np.int64))
    np.save(folder / "variant_ids.npy", np.asarray(variant_ids, dtype=np.int64))
    info = {
        "layer_version": LAYER_VERSION,
        **source,
        "files": {name: _sha256(model_folder / name) for name in MODEL_FILES},
        "notice": NOTICE,
        "snapshot_date": snapshot_date,
        "database": database.name,
        "built": datetime.now().astimezone().isoformat(timespec="seconds"),
        "seconds": round(seconds, 1),
        "wordings": len(texts),
        "dimensions": int(stored.shape[1]),
        "scale": _SCALE,
        "groups": groups,
    }
    (folder / "info.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    print(
        f"Prepared {len(texts):,} wordings in {seconds:.1f} seconds "
        f"({stored.nbytes / 1e9:.2f} GB) in {folder}",
        file=log or sys.stdout,
    )
    return folder


class MeaningIndex:
    """The prepared numbers for one snapshot, read into memory for searching."""

    def __init__(self, database: Path, snapshot_date: str) -> None:
        folder = layer_dir(database)
        info_file = folder / "info.json"
        if not info_file.is_file():
            raise FileNotFoundError(
                f"meaning search isn't prepared for {database}. "
                f"Prepare it with: python -m metablue_vocab.meaning {database}"
            )
        info = json.loads(info_file.read_text(encoding="utf-8"))
        if info.get("layer_version") != LAYER_VERSION or info.get("snapshot_date") != snapshot_date:
            raise ValueError(
                f"the meaning-search files in {folder} were prepared for a different snapshot "
                f"or an older version. Prepare them again with: "
                f"python -m metablue_vocab.meaning {database}"
            )
        self.notice: str = info["notice"]
        self.model = StaticModel(folder / "model")
        stored = np.load(folder / "vectors.npy")
        # Comparing is about 10 times faster at full size than straight from one byte each.
        self.vectors: Vectors = stored.astype(np.float32) / info["scale"]
        self.heading_ids: NDArray[np.int64] = np.load(folder / "heading_ids.npy")
        self.variant_ids: NDArray[np.int64] = np.load(folder / "variant_ids.npy")
        self.groups: dict[tuple[str, str], tuple[int, int]] = {
            (group["vocabulary"], group["category"]): (group["start"], group["end"])
            for group in info["groups"]
        }

    def closest(
        self, phrase: str, depth: int, groups: Iterable[tuple[str, str]]
    ) -> dict[tuple[str, str], list[tuple[int, int]]]:
        """Each shortlist's headings closest in meaning to the phrase, best first, as
        (heading id, the "used for" wording's id or -1 for the heading's own wording)."""
        query = self.model.encode([as_text(phrase)])[0]
        found: dict[tuple[str, str], list[tuple[int, int]]] = {}
        for group in groups:
            start, end = self.groups[group]
            if end == start or not query.any():
                found[group] = []
                continue
            similarity = self.vectors[start:end] @ query
            reach = min(len(similarity), depth * _REACH)
            top = np.argpartition(-similarity, reach - 1)[:reach]
            top = top[np.argsort(-similarity[top], kind="stable")]
            closest: list[tuple[int, int]] = []
            seen: set[int] = set()
            for index in top:
                heading_id = int(self.heading_ids[start + index])
                if heading_id not in seen:
                    seen.add(heading_id)
                    closest.append((heading_id, int(self.variant_ids[start + index])))
                if len(closest) == depth:
                    break
            found[group] = closest
        return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Prepare meaning-based search for a vocabulary snapshot (ADR 0008)."
    )
    parser.add_argument("database", type=Path)
    parser.add_argument(
        "--model-dir", type=Path, help="use the model's files from here instead of downloading"
    )
    args = parser.parse_args(argv)
    build(args.database, args.model_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
