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
