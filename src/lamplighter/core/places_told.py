"""Reads the places a service named in its answer, each with its name. Pure."""

import unicodedata

from lamplighter.ports import SendRule

# What an answer may put round a name or a place, as a list's dash or bold marks.
_MARKS = " \t-*`"
# What ends a line for some readers and not for others, so a name or a topic that
# holds one could pass for a line of the answer's own.
_OTHER_LINE_ENDS = "\v\f\x1c\x1d\x1e\x85\u2028\u2029"
# The alphabets whose letters may look like another's.
_LIKE_EACH_OTHER = ("LATIN", "CYRILLIC", "GREEK", "ARMENIAN", "CHEROKEE", "COPTIC")


def place_called(name: str, to: str, answer: str, rule: SendRule) -> bool:
    """Say whether an answer is clear that the place `to`, and no other, has this name.

    Others write some of an answer, such as what a channel is for, and may write there
    what looks like a place. Only the first place stands before all they wrote, so it
    must be the one. The rest may only speak against it.
    """
    if any(end in answer for end in _OTHER_LINE_ENDS) or _mixes_alphabets(name):
        return False

    called = bare_name(name)
    told = [(bare_name(each), place) for each, place in _places_told(answer, rule)]
    return told[:1] == [(called, to)] and all(
        (each == called) == (place == to) for each, place in told
    )


def bare_name(name: str) -> str:
    """Give a channel's name without its mark, since it is written either way."""
    return name.removeprefix("#")


def _mixes_alphabets(name: str) -> bool:
    # `book` with two Russian letters is another channel, and looks the same.
    kinds = {unicodedata.name(each, "").split(" ")[0] for each in name}
    return len(kinds & set(_LIKE_EACH_OTHER)) > 1


def _places_told(answer: str, rule: SendRule) -> tuple[tuple[str, str], ...]:
    # Each name with the place right after it, in the order they stand.
    found: list[tuple[str, str]] = []
    name: str | None = None
    for line in answer.split("\n"):
        bare = line.strip().strip(_MARKS)
        if bare.startswith(rule.name_line):
            name = bare.removeprefix(rule.name_line).strip(_MARKS)
        elif bare.startswith(rule.place_line) and name is not None:
            found.append((name, bare.removeprefix(rule.place_line).strip(_MARKS)))
    return tuple(found)
