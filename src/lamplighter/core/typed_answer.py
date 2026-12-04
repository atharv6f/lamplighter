"""How a line you typed is read as an answer: yes, no, or neither. Pure."""

from typing import Literal

type TypedAnswer = Literal["yes", "no"]


def typed_answer(text: str) -> TypedAnswer | None:
    """Give `yes` or `no` for a line that is that word, or None for any other line.

    Spaces and tabs at the ends are taken off and the case does not count.
    Only ASCII is read, so a letter that looks like a Latin one never makes
    a yes.
    """
    word = text.strip(" \t")
    if not word.isascii():
        return None
    word = word.lower()
    return "yes" if word == "yes" else "no" if word == "no" else None
