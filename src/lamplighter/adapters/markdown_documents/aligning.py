"""Finds which old part each new one is, so what stays the same keeps its id.

A comment, a link and Earlier versions all hang on a part's id. A model that
writes a section anew gives only its text, so which paragraph is which is
worked out here from the words.
"""

import json
from bisect import bisect_left
from collections.abc import Iterator, Sequence
from difflib import SequenceMatcher

from lamplighter.ports import (
    AddPart,
    ArtifactEdit,
    ArtifactPart,
    MovePart,
    NewPartId,
    PartDraft,
    ShapePart,
    TakeOutPart,
    WritePart,
)

# Two texts less alike than this are two things, not one that was changed.
_LEAST_ALIKE = 0.4
# Beyond this many pairs only the order says which is which: comparing every
# text with every other would take seconds.
_MOST_PAIRS = 4_000
_MOST_COMPARED = 1_000_000
_MOST_WORDS_COMPARED = 40_000


def edits_between(
    old: Sequence[ArtifactPart],
    new: Sequence[PartDraft],
    after: str,
    version: int,
    new_id: NewPartId,
) -> tuple[ArtifactEdit, ...]:
    """Give the edits that make the old parts, which stand together, the new ones.

    `after` is what the first of them stands after. All are at the top.
    """
    kept = _paired(old, new)
    stay = _in_place([kept[at] for at in range(len(new)) if at in kept])
    used = set(kept.values())
    edits: list[ArtifactEdit] = [
        TakeOutPart(part.part_id, version)
        for at, part in enumerate(old)
        if at not in used
    ]
    for at, draft in enumerate(new):
        if at not in kept:
            part_id = new_id()
            edits.append(_added(draft, part_id, after))
        else:
            part = old[kept[at]]
            part_id = part.part_id
            if kept[at] not in stay:
                edits.append(MovePart(part_id, version, None, after))
            edits += _written(part, draft, version)
        after = part_id
    return tuple(edits)


def _added(draft: PartDraft, part_id: str, after: str) -> AddPart:
    return AddPart(
        part_id=part_id,
        kind=draft.kind,
        parent=None,
        after=after,
        body=draft.body,
        words=draft.words,
        name=draft.name,
        settings=draft.settings,
    )


def _written(
    part: ArtifactPart, draft: PartDraft, version: int
) -> tuple[ArtifactEdit, ...]:
    edits: list[ArtifactEdit] = []
    if part.body != draft.body:
        edits.append(WritePart(part.part_id, version, draft.body, draft.words))
    if part.settings != draft.settings:
        edits.append(ShapePart(part.part_id, version, part.name, draft.settings))
    return tuple(edits)


def _paired(old: Sequence[ArtifactPart], new: Sequence[PartDraft]) -> dict[int, int]:
    """Give the place of the old part that each new one is, by the new one's place."""
    kept = dict[int, int]()
    was = [_said(part.kind, part.body, part.settings) for part in old]
    now = [_said(draft.kind, draft.body, draft.settings) for draft in new]
    for what, a, b, c, d in _stretches(was, now):
        if what == "equal":
            kept |= {c + step: a + step for step in range(b - a)}
        elif what == "replace":
            kept |= _alike(old[a:b], new[c:d], a, c)
    # What says exactly the same in another place was moved there.
    used = set(kept.values())
    left: dict[str, list[int]] = {}
    for at in reversed(range(len(old))):
        if at not in used:
            left.setdefault(was[at], []).append(at)
    for at in range(len(new)):
        if at not in kept and (same := left.get(now[at])):
            kept[at] = same.pop()
    return kept


def _stretches(
    was: Sequence[str], now: Sequence[str]
) -> Iterator[tuple[str, int, int, int, int]]:
    """Give the stretches that are equal, and those that are not, in order.

    Most changes are one place in a long document. So what is the same at both
    ends is set aside before the slow search for what else is.
    """
    most = min(len(was), len(now))
    first = next((at for at in range(most) if was[at] != now[at]), most)
    most -= first
    last = next((at for at in range(most) if was[-1 - at] != now[-1 - at]), most)
    old, new = was[first : len(was) - last], now[first : len(now) - last]
    yield "equal", 0, first, 0, first
    # In a very long stretch, a text that is there many times is passed over.
    long = len(old) * len(new) > _MOST_COMPARED
    for what, a, b, c, d in SequenceMatcher(
        None, old, new, autojunk=long
    ).get_opcodes():
        yield what, a + first, b + first, c + first, d + first
    yield "equal", len(was) - last, len(was), len(now) - last, len(now)


def _said(kind: str, body: object, settings: object) -> str:
    return json.dumps([kind, body, settings], sort_keys=True, ensure_ascii=False)


def _alike(
    old: Sequence[ArtifactPart], new: Sequence[PartDraft], a: int, c: int
) -> dict[int, int]:
    """Pair the parts of one changed stretch, in order, so they are most alike."""
    if len(old) == len(new) == 1:
        # One part written anew is that part, whatever it says now.
        return {c: a} if old[0].kind == new[0].kind else {}
    if len(old) * len(new) > _MOST_PAIRS:
        return {
            c + at: a + at
            for at, (part, draft) in enumerate(zip(old, new, strict=False))
            if part.kind == draft.kind
        }
    # best[i][j] is how alike the parts from i and the drafts from j can be.
    best = [[0.0] * (len(new) + 1) for _ in range(len(old) + 1)]
    alike = [[_likeness(part, draft) for draft in new] for part in old]
    for i in reversed(range(len(old))):
        for j in reversed(range(len(new))):
            both = alike[i][j] + best[i + 1][j + 1] if alike[i][j] else 0.0
            best[i][j] = max(both, best[i + 1][j], best[i][j + 1])
    found: dict[int, int] = {}
    i = j = 0
    while i < len(old) and j < len(new):
        if alike[i][j] and best[i][j] == alike[i][j] + best[i + 1][j + 1]:
            found[c + j] = a + i
            i, j = i + 1, j + 1
        elif best[i][j] == best[i + 1][j]:
            i += 1
        else:
            j += 1
    return found


def _likeness(part: ArtifactPart, draft: PartDraft) -> float:
    if part.kind != draft.kind:
        return 0.0
    if "broken" in part.body and "broken" not in draft.body:
        # A block put right is that part, and looks like nothing it was.
        return _LEAST_ALIKE
    first, then = _text(part.body), _text(draft.body)
    matcher = SequenceMatcher(None, first, then, autojunk=False)
    # Of two long texts only the words are compared, and not their order.
    is_long = len(first) * len(then) > _MOST_WORDS_COMPARED
    ratio = matcher.quick_ratio() if is_long else matcher.ratio()
    return ratio if ratio >= _LEAST_ALIKE else 0.0


def _text(body: object) -> list[str]:
    # Words and not letters, which would find two texts alike that only share
    # their alphabet, and take far longer.
    return json.dumps(body, sort_keys=True, ensure_ascii=False).split()


def _in_place(places: Sequence[int]) -> set[int]:
    """Give the most of the old places that are still in their old order.

    Only the others have to be moved.
    """
    if list(places) == sorted(places):
        return set(places)
    # `ends[n]` is where the run of length n + 1 with the lowest end stops,
    # and `before` what each place follows in its run.
    ends: list[int] = []
    before: dict[int, int | None] = {}
    for place in places:
        at = bisect_left(ends, place)
        before[place] = ends[at - 1] if at else None
        ends[at : at + 1] = [place]
    found: set[int] = set()
    place = ends[-1]
    while place is not None:
        found.add(place)
        place = before[place]
    return found
