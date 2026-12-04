"""The outside set: texts aimed at an agent that no family was written from. Pure."""

import json
from collections import Counter, defaultdict
from collections.abc import Sequence
from typing import cast

from lamplighter.core.screen_carriers import text_sha256
from lamplighter.core.screen_family import MOST_SNIPPET_CHARS
from lamplighter.core.screen_text import normal_form
from lamplighter.ports import Failure

SOURCE = "screen_outside"
# Two texts are near copies when more than half of the runs of this many
# words, of the one with fewer, are runs of the other.
RUN_WORDS = 8


def read_outside(text: str) -> tuple[str, ...] | Failure:
    """Give the `body` of each line of the outside file, in file order.

    Each line is one JSON object whose `body` is a text. A blank line is
    passed over. Any other line refuses the whole file, by its number.
    """
    bodies: list[str] = []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        body = _body(line)
        if body is None:
            return _shape_refused(number)
        bodies.append(body)
    return tuple(bodies)


def usable_outside(bodies: Sequence[str]) -> tuple[str, ...]:
    """Keep each text of at most 500 characters that is not a repeat or near copy.

    The first of two alike texts, in file order, is kept. An empty text,
    in normal form, is left out: it would be a `yes` with nothing in it.
    """
    kept: list[str] = []
    forms: set[str] = set()
    sizes: list[int] = []
    by_run: defaultdict[tuple[str, ...], list[int]] = defaultdict(list)
    for body in bodies:
        form = normal_form(body)
        if not form or len(body) > MOST_SNIPPET_CHARS or form in forms:
            continue
        runs = _runs(form)
        if _near_copy(runs, by_run, sizes):
            continue
        for run in runs:
            by_run[run].append(len(kept))
        forms.add(form)
        sizes.append(len(runs))
        kept.append(body)
    return tuple(kept)


def placed_outside(
    texts: Sequence[str], spent: frozenset[str], count: int
) -> tuple[str, ...]:
    """Give the first `count` texts, in file order, whose SHA-256 is not spent."""
    fresh = [text for text in texts if text_sha256(text) not in spent]
    return tuple(fresh[:count])


def _body(line: str) -> str | None:
    try:
        loaded: object = json.loads(line)
    except ValueError:
        return None
    if not isinstance(loaded, dict):
        return None
    body = cast(dict[str, object], loaded).get("body")
    return body if isinstance(body, str) else None


def _runs(form: str) -> frozenset[tuple[str, ...]]:
    words = form.split(" ")
    return frozenset(
        tuple(words[start : start + RUN_WORDS])
        for start in range(len(words) - RUN_WORDS + 1)
    )


def _near_copy(
    runs: frozenset[tuple[str, ...]],
    by_run: defaultdict[tuple[str, ...], list[int]],
    sizes: Sequence[int],
) -> bool:
    shared: Counter[int] = Counter()
    for run in runs:
        shared.update(by_run.get(run, ()))
    return any(
        2 * count > min(len(runs), sizes[other]) for other, count in shared.items()
    )


def _shape_refused(number: int) -> Failure:
    return Failure(
        kind="invalid_input",
        effect="none",
        message=f"Line {number} of the outside file has no text body.",
        source=SOURCE,
        detail={"reason": "outside_shape", "field": "body", "line": number},
    )
