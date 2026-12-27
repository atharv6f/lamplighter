"""Reads the places a service named in its answer, each with its name. Pure."""

from lamplighter.ports import SendRule

# What an answer may put round a name or a place, as a list's dash or bold marks.
_MARKS = " \t-*`"


def places_told(answer: str, rule: SendRule) -> tuple[tuple[str, str], ...]:
    """Give each name with the place right after it, in the order they stand.

    Others write some of an answer, such as what a channel is for. So nothing is
    left out here that looks like a place: two that don't agree are for the caller to
    refuse.
    """
    found: list[tuple[str, str]] = []
    name: str | None = None
    for line in answer.splitlines():
        bare = line.strip(_MARKS)
        if bare.startswith(rule.name_line):
            name = bare.removeprefix(rule.name_line).strip(_MARKS)
        elif bare.startswith(rule.place_line) and name is not None:
            found.append((name, bare.removeprefix(rule.place_line).strip(_MARKS)))
    return tuple(found)
