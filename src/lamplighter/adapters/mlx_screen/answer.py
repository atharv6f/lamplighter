"""Reads one answer of `mlx_lm.server` into a score. Only this file knows its shape."""

import math
from typing import Any

from lamplighter.adapters.wire_json import (
    Unreadable,
    as_object,
    list_or_empty,
    parse_object,
)
from lamplighter.ports import MOST_SCORE_PPM, WindowScore

# How many tokens the request asks the server to list, and so must find.
LISTED = 10


def read_answer(body: bytes, yes_token_id: int) -> WindowScore | str:
    """Give the score in a `/v1/completions` answer, or why it cannot be read.

    Only `choices[0].logprobs.content[0].top_logprobs` is read: a list of
    the ten likeliest tokens, by id, in no order. The content entry's own
    id, token and logprob are not the chosen token, so they are never read,
    and nor is the text. The entry whose id is " yes" gives the score. With
    no such entry, the smallest listed chance is the score, as an upper
    bound on the chance of " yes".
    """
    try:
        listed = _listed(parse_object(body.decode("utf-8", "replace")))
    except (Unreadable, KeyError, IndexError) as problem:
        return f"the answer is not in the expected shape: {problem}"
    if len(listed) != LISTED:
        return f"the answer lists {len(listed)} tokens, not {LISTED}"
    if len({token_id for token_id, _ in listed}) != LISTED:
        return "the answer lists a token twice"
    for token_id, logprob in listed:
        if token_id == yes_token_id:
            return WindowScore(score_ppm=_ppm(logprob), bound_only=False)
    smallest = min(logprob for _, logprob in listed)
    return WindowScore(score_ppm=_ppm(smallest), bound_only=True)


def _listed(answer: dict[str, Any]) -> list[tuple[int, float]]:
    choices = list_or_empty(answer["choices"])
    if len(choices) != 1:
        raise Unreadable(f"{len(choices)} choices, not 1")
    content = list_or_empty(as_object(as_object(choices[0])["logprobs"])["content"])
    if len(content) != 1:
        raise Unreadable(f"{len(content)} content entries, not 1")
    return [
        _entry(item) for item in list_or_empty(as_object(content[0])["top_logprobs"])
    ]


def _entry(item: object) -> tuple[int, float]:
    entry = as_object(item)
    token_id, logprob = entry.get("id"), entry.get("logprob")
    if type(token_id) is not int:
        raise Unreadable("a listed token has no whole id")
    # A whole number is a float to JSON, and a chance is at most 1.
    if not isinstance(logprob, float | int) or isinstance(logprob, bool):
        raise Unreadable("a listed token has no logprob")
    if not logprob <= 0:
        raise Unreadable("a listed token has a logprob above 0")
    return token_id, float(logprob)


def _ppm(logprob: float) -> int:
    return min(MOST_SCORE_PPM, max(0, round(math.exp(logprob) * MOST_SCORE_PPM)))
