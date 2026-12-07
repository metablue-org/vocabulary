"""The local vocabulary database: subject, genre/form and class lookups (ADR 0002).

    from metablue_vocab import VocabDatabase

    with VocabDatabase(path) as vocab:
        shortlists = vocab.search("Ghosts -- Minnesota")

What a tool calls and what comes back is documented in the README. Anything not
listed here is internal and may change without notice.
"""

from importlib.metadata import version

from metablue_vocab.schema import SCHEMA_VERSION
from metablue_vocab.search import CATEGORY_ORDER, VOCABULARY_ORDER, Candidate, VocabDatabase

__version__ = version("metablue-vocabulary")
__all__ = [
    "CATEGORY_ORDER",
    "SCHEMA_VERSION",
    "VOCABULARY_ORDER",
    "Candidate",
    "VocabDatabase",
    "__version__",
]
