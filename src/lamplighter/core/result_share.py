"""How much each result of one reply keeps, so together they fit one cap. Pure."""

from collections.abc import Sequence

from lamplighter.core.event_types import MODEL_RESPONSE, TOOL_RESULT
from lamplighter.core.token_estimate import Rate, tokens_at
from lamplighter.ports import Event, ToolResultPart, from_stored


def result_levels(
    events: Sequence[Event], rate: Rate, cap: int, whole: frozenset[int] = frozenset()
) -> dict[int, int]:
    """Give, by the seq of each reply, the tokens each of its results may keep.

    The results of one reply together keep no more than `cap`, so a reply
    that makes many calls at once brings no more into the prompt than a
    reply of one. A result under its even share keeps all of it, and what
    it leaves goes to the larger ones. Sizes are of the text as saved, at
    the fixed `rate`, so a later trim or stub never moves a cut. `whole` are
    the seqs of results that are never cut, which take nothing of the cap.
    """
    sizes: dict[int, list[int]] = {}
    reply = 0
    for event in events:
        if event.type == MODEL_RESPONSE:
            reply = event.seq
        elif event.type == TOOL_RESULT and event.seq not in whole:
            text = from_stored(ToolResultPart, event.payload).text
            sizes.setdefault(reply, []).append(tokens_at(rate, len(text.encode())))
    return {seq: share_level(found, cap) for seq, found in sizes.items()}


def share_level(sizes: Sequence[int], cap: int) -> int:
    """Give the most each size may keep so that together they keep at most `cap`.

    The smallest are kept whole while each is under an even share of what
    is left, and the rest are each cut to the even share of what is left
    then. When all fit, the level is `cap` itself.
    """
    left = cap
    ordered = sorted(sizes)
    for place, size in enumerate(ordered):
        even = left // (len(ordered) - place)
        if size > even:
            return even
        left -= size
    return cap
