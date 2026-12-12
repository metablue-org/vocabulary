"""Make the tiny model in tests/fixtures/meaning-model, for testing meaning search offline.

    uv run python tests/fixtures/make_meaning_model.py

It has the same files and layout as the light model ADR 0008 chose (a static model: one
vector per word piece), but only a few words, with meanings set by hand along seven lines:
music, city planning, maps, land, art, civic life and everything else. So "zoning", a
word no heading in the fixtures uses, means the same as "planning"; "cartography" means
"maps"; and "townscape" means "civic", which leads to "Civic improvement" through its
"used for" wording "Civic betterment". Running it again writes the same files.
"""

import json
import struct
from pathlib import Path

import numpy as np
from tokenizers import Tokenizer, models, normalizers, pre_tokenizers

OUT = Path(__file__).parent / "meaning-model"
UNKNOWN = "[UNK]"
SPECIAL = ["[PAD]", UNKNOWN, "[CLS]", "[SEP]", "[MASK]"]
# word: (music, city planning, maps, land, art, civic life, other)
WORDS = {
    "music": (1, 0, 0, 0, 0, 0, 0),
    "popular": (0.5, 0, 0, 0, 0, 0, 0.5),
    "rock": (1, 0, 0, 0, 0, 0, 0),
    "songs": (1, 0, 0, 0, 0, 0, 0),
    "city": (0, 0.7, 0, 0, 0, 0, 0.3),
    "planning": (0, 1, 0, 0, 0, 0, 0),
    "zoning": (0, 1, 0, 0, 0, 0, 0),
    "civic": (0, 0, 0, 0, 0, 1, 0),
    "betterment": (0, 0, 0, 0, 0, 1, 0),
    "townscape": (0, 0, 0, 0, 0, 1, 0),
    "improvement": (0, 0, 0, 0, 0, 0, 1),
    "land": (0, 0, 0, 1, 0, 0, 0),
    "use": (0, 0, 0, 0.3, 0, 0, 0.7),
    "maps": (0, 0, 1, 0, 0, 0, 0),
    "cartography": (0, 0, 1, 0, 0, 0, 0),
    "gravity": (0, 0, 0.2, 0, 0, 0, 0.8),
    "anomaly": (0, 0, 0, 0, 0, 0, 1),
    "art": (0, 0, 0, 0, 1, 0, 0),
    "multimedia": (0, 0, 0, 0, 1, 0, 0),
    "-": (0, 0, 0, 0, 0, 0, 0.1),
    "(": (0, 0, 0, 0, 0, 0, 0.1),
    ")": (0, 0, 0, 0, 0, 0, 0.1),
}


def main() -> None:
    OUT.mkdir(exist_ok=True)
    tokens = SPECIAL + list(WORDS)
    vocab = {token: index for index, token in enumerate(tokens)}
    tokenizer = Tokenizer(models.WordPiece(vocab=vocab, unk_token=UNKNOWN))
    tokenizer.normalizer = normalizers.BertNormalizer(lowercase=True)
    tokenizer.pre_tokenizer = pre_tokenizers.BertPreTokenizer()
    tokenizer.save(str(OUT / "tokenizer.json"))
    saved = (OUT / "tokenizer.json").read_text(encoding="utf-8")
    (OUT / "tokenizer.json").write_text(saved.rstrip("\n") + "\n", encoding="utf-8", newline="\n")

    vectors = np.zeros((len(tokens), 7), dtype="<f4")
    for token, values in WORDS.items():
        vectors[vocab[token]] = values
    data = vectors.tobytes()
    header = json.dumps(
        {
            "embeddings": {
                "dtype": "F32",
                "shape": list(vectors.shape),
                "data_offsets": [0, len(data)],
            }
        }
    ).encode()
    header += b" " * (-len(header) % 8)  # safetensors pads the header to 8 bytes
    (OUT / "model.safetensors").write_bytes(struct.pack("<Q", len(header)) + header + data)
    config = {"model_type": "model2vec", "hidden_dim": 7, "normalize": True}
    (OUT / "config.json").write_text(json.dumps(config) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
