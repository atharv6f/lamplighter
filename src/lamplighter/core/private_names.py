"""Finds the full names a call would send that only a private text holds. Pure.

Which words name a person is not in their shape, so a NameFinder says it.
It takes a few thousandths of a second for each line, and a session may
have read thousands. Only the lines that share two neighbouring words with
what would be sent are given to it: the others hold no name that goes out.
A first name alone is never looked for, as too many of them are also words.
"""

import re
from collections import Counter
from collections.abc import Iterator, Sequence
from itertools import pairwise

from lamplighter.core.private_detail import PrivateDetail

_WORD = re.compile(r"\w+")
# A pair such as "Boise Idaho" may stand in every row of a long table. A few
# of its lines show whether it is a name.
_MOST_LINES_OF_A_PAIR = 5
# A line may be a whole file with no line break. A finder needs only the
# words around a name to know it.
_CHARS_AROUND = 200
# A mail's header writes a person as `Name <address>`, which is no sentence,
# so a finder misses it.
_HEADER = re.compile(
    r"([^\W\d_][\w'.-]*(?: [^\W\d_][\w'.-]*){1,4})[\"']? <[^<>\s]+@[^<>\s]+>"
)

type _Pair = tuple[str, str]


def passages_to_read(
    sent: str, shared: Sequence[str], private: Sequence[str]
) -> tuple[str, ...]:
    """Give the parts of the `private` texts that may hold a name that `sent` has.

    Two words that a `shared` text has side by side may go out, so they
    are no reason to read a line.
    """
    new = {pair for pair, _, _ in _pairs(sent)}
    for text in shared:
        new -= {pair for pair, _, _ in _pairs(text)}
    if not new:
        return ()
    seen = Counter[_Pair]()
    passages: list[str] = []
    for line in (line for text in private for line in text.splitlines()):
        for pair, start, end in _pairs(line):
            if pair not in new or seen[pair] == _MOST_LINES_OF_A_PAIR:
                continue
            if line[start:end].islower():
                continue
            seen[pair] += 1
            passages.append(line[max(0, start - _CHARS_AROUND) : end + _CHARS_AROUND])
    return tuple(dict.fromkeys(passages))


def names_sent(
    people: Sequence[str], passages: Sequence[str], sent: str, shared: Sequence[str]
) -> tuple[PrivateDetail, ...]:
    """Give the full names `sent` holds that no `shared` text does.

    `people` are the names a finder gave for the `passages`. Of a longer
    name, such as "Grant M. Hollis Jr", the part that `sent` holds counts.
    """
    headed = [name for passage in passages for name in _HEADER.findall(passage)]
    parts = [_part_in(sent, name) for name in (*people, *headed)]
    return tuple(
        dict.fromkeys(
            part
            for part in parts
            if part is not None and not any(part.is_in(text) for text in shared)
        )
    )


def _pairs(text: str) -> Iterator[tuple[_Pair, int, int]]:
    # Each two words side by side, and where they start and end.
    for first, second in pairwise(_WORD.finditer(text)):
        pair = (first.group().casefold(), second.group().casefold())
        yield pair, first.start(), second.end()


def _part_in(sent: str, name: str) -> PrivateDetail | None:
    # The longest run of the name's words that is sent, of two or more.
    words = name.split()
    for size in range(len(words), 1, -1):
        for start in range(len(words) - size + 1):
            part = PrivateDetail("name", " ".join(words[start : start + size]))
            if part.is_in(sent):
                return part
    return None
