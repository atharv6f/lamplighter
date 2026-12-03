"""Reads a plain shell line into the words bash would pass to its command."""

import shlex
import string

# The longest line that is read at all.
MOST_LINE_CHARS = 10_000
# With only these characters bash does no expansion, no redirection, no
# second command and no substitution. All it does to a word is take its
# quotes off, and `shlex` does the same.
_PLAIN_CHARS = frozenset(string.ascii_letters + string.digits + " -_./:,+@%='\"")
# A first word that is one of these starts bash's own grammar, not a command.
RESERVED_WORDS = frozenset(
    {
        "if",
        "then",
        "else",
        "elif",
        "fi",
        "case",
        "esac",
        "for",
        "select",
        "while",
        "until",
        "do",
        "done",
        "in",
        "function",
        "time",
        "coproc",
    }
)


def shell_words(line: str) -> tuple[str, ...] | None:
    """Give the words bash would pass, or None when the line is not plain.

    A plain line has 1 to MOST_LINE_CHARS characters, all of them plain,
    splits into at least one word with every quote closed, and its first
    word, as written with its quotes, is not a reserved word and holds no
    `=`. Nor does the first word start with `%`, quoted or not, which bash
    reads as a job to bring back.
    """
    if not 1 <= len(line) <= MOST_LINE_CHARS or not set(line) <= _PLAIN_CHARS:
        return None
    try:
        words = tuple(shlex.split(line, comments=False, posix=True))
    except ValueError:
        # An unclosed quote.
        return None
    if not words:
        return None
    written = _first_as_written(line)
    if written in RESERVED_WORDS or "=" in written:
        return None
    if words[0].startswith("%"):
        return None
    return words


def command_matches(rule: tuple[str, ...], words: tuple[str, ...]) -> bool:
    """Say whether a rule's words match a line's words.

    They match when they are equal, or, when the rule's last word is `*`,
    when the line's words start with the rule's other words.
    """
    if rule and rule[-1] == "*":
        front = rule[:-1]
        return words[: len(front)] == front
    return words == rule


def _first_as_written(line: str) -> str:
    # From the first character that is not a space, up to the first space
    # that is outside quotes. A plain line has no other kind of blank.
    text = line.lstrip(" ")
    quote = ""
    for place, char in enumerate(text):
        if quote:
            if char == quote:
                quote = ""
        elif char in "'\"":
            quote = char
        elif char == " ":
            return text[:place]
    return text
