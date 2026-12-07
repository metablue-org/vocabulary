"""Text handling shared by the vocabulary build and search."""

import re
import unicodedata

# Words so common that matching on them alone returns noise and slows search down.
_STOPWORDS = frozenset("a an and as at by for from in into of on or the to with".split())


def nfc(text: str) -> str:
    """Join accents to their letters. Library records often store them separately."""
    return unicodedata.normalize("NFC", text)


def label_key(label: str) -> str:
    """The form used for exact matching: ignores case, spacing and how accents are stored.

    Punctuation is kept on purpose: "Chemistry, Organic" is a real heading and
    "Chemistry Organic" is not.
    """
    return " ".join(nfc(label).casefold().split())


def heading_parts(phrase: str) -> list[str]:
    """A phrase's main heading and subdivisions, split at LC's double dashes (ADR 0007).

    "Ghosts -- Minnesota" gives ["Ghosts", "Minnesota"]. A phrase without dashes is one part.
    """
    return [part.strip() for part in nfc(phrase).split("--") if part.strip()]


def search_words(phrase: str) -> list[str]:
    """The words of a topic phrase that search uses: each once, without the stopwords."""
    words = re.findall(r"\w+", nfc(phrase))
    useful = [w for w in words if w.casefold() not in _STOPWORDS] or words
    return list(dict.fromkeys(useful))


def fts_query(phrase: str, every_word: bool = False) -> str | None:
    """Turn a topic phrase into a safe SQLite full-text query.

    It matches any of the phrase's words, or with every_word, only text with all of them.
    Each word is quoted, so nothing in the phrase is read as query syntax.
    """
    words = search_words(phrase)
    if not words:
        return None
    return (" AND " if every_word else " OR ").join(f'"{w}"' for w in words)


def narrowed_query(words: list[str], common: set[str]) -> str:
    """A full-text query for the phrase's words that leaves out text whose only link to
    the phrase is one common word (ADR 0006).

    Each uncommon word matches on its own. A common word matches only alongside another
    word of the phrase. With no common words, it is the same as fts_query.
    """
    parts = []
    for word in words:
        if word not in common:
            parts.append(f'"{word}"')
            continue
        others = " OR ".join(f'"{other}"' for other in words if other != word)
        parts.append(f'("{word}" AND ({others}))' if others else f'"{word}"')
    return " OR ".join(parts)


def word_runs(phrase: str, longest: int) -> set[str]:
    """Every run of consecutive words in the phrase, up to this many words long, in the
    form used for exact matching. Runs keep stopwords: "Law and legislation"."""
    words = re.findall(r"\w+", nfc(phrase))
    return {
        label_key(" ".join(words[start:end]))
        for start in range(len(words))
        for end in range(start + 1, min(len(words), start + longest) + 1)
    }
