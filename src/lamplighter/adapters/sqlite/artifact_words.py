"""The word indexes over the titles and the parts of artifacts.

Each index keeps no copy of the text. So a text that goes must be given to
the index as it was, and each function here runs in the same transaction
as the change of the text.
"""

import re
import sqlite3
import unicodedata
from collections.abc import Iterator

# A word as the indexes split text: letters and digits, in any script.
_WORD = re.compile(r"[^\W_]+")


def show_words(c: sqlite3.Connection, contents_id: int, words: str) -> None:
    """Let a search find a part by its words."""
    c.execute(
        "INSERT INTO artifact_words (rowid, words) VALUES (?, ?)", (contents_id, words)
    )


def hide_words(c: sqlite3.Connection, contents_id: int, words: str) -> None:
    """Stop a search from finding a part by these words, which it had until now."""
    c.execute(
        "INSERT INTO artifact_words (artifact_words, rowid, words)"
        " VALUES ('delete', ?, ?)",
        (contents_id, words),
    )


def show_title(c: sqlite3.Connection, artifact_no: int, title: str) -> None:
    """Let a search find an artifact by its title."""
    c.execute(
        "INSERT INTO artifact_titles (rowid, title) VALUES (?, ?)", (artifact_no, title)
    )


def hide_title(c: sqlite3.Connection, artifact_no: int, title: str) -> None:
    """Stop a search from finding an artifact by this title, which it had until now."""
    c.execute(
        "INSERT INTO artifact_titles (artifact_titles, rowid, title)"
        " VALUES ('delete', ?, ?)",
        (artifact_no, title),
    )


def questions(typed: str) -> Iterator[str]:
    """Give what to ask an index for the words typed: whole words, then half a one.

    Every word is quoted, so nothing typed is read as the index's own
    language. Nothing is given when no word was typed.
    """
    words = _quoted(typed)
    if words:
        whole = " ".join(words)
        yield whole
        yield f"{whole} *"


def questions_apart(typed: str) -> tuple[str, ...]:
    """Give one question for each word typed, the last of them for its beginning.

    Nothing is given for fewer than two words, which can't stand apart.
    """
    words = _quoted(typed)
    if len(words) < 2:
        return ()
    return (*dict.fromkeys(words[:-1]), f"{words[-1]} *")


def _quoted(typed: str) -> list[str]:
    # An accent typed as a mark of its own is no letter, and would cut its
    # word in two.
    composed = unicodedata.normalize("NFC", typed)
    return [f'"{word}"' for word in _WORD.findall(composed)]
