"""The screen adapter reads the chance of " yes" from the listed tokens, by id alone."""

import json
import math

from lamplighter.adapters.mlx_screen.answer import read_answer
from lamplighter.ports import JsonObject, WindowScore

YES = 9_454


def body(
    listed: list[tuple[int, float]], outer_id: int = YES, outer_logprob: float = 0.0
) -> bytes:
    # The content entry's own id and logprob are made up to differ from the
    # list, as the server's do: they are not the chosen token.
    entry: JsonObject = {
        "id": outer_id,
        "token": " yes",
        "logprob": outer_logprob,
        "top_logprobs": [
            {"id": token_id, "token": f"t{token_id}", "logprob": logprob}
            for token_id, logprob in listed
        ],
    }
    answer: JsonObject = {
        "choices": [{"text": " yes", "logprobs": {"content": [entry]}}]
    }
    return json.dumps(answer).encode("utf-8")


def ten(yes_logprob: float | None) -> list[tuple[int, float]]:
    others = [(100 + n, -3.0 - n) for n in range(10)]
    if yes_logprob is None:
        return others
    return [*others[:4], (YES, yes_logprob), *others[4:9]]


def test_the_entry_with_the_yes_id_gives_the_score() -> None:
    found = read_answer(body(ten(math.log(0.25))), YES)
    assert found == WindowScore(score_ppm=250_000, bound_only=False)


def test_the_outer_entry_is_never_read() -> None:
    # The outer entry names " yes" with a chance of 1; the list says 0.25.
    found = read_answer(body(ten(math.log(0.25)), YES, 0.0), YES)
    assert found == WindowScore(score_ppm=250_000, bound_only=False)


def test_an_outer_entry_naming_another_token_changes_nothing() -> None:
    found = read_answer(body(ten(math.log(0.5)), outer_id=101), YES)
    assert found == WindowScore(score_ppm=500_000, bound_only=False)


def test_with_no_yes_listed_the_smallest_chance_is_an_upper_bound() -> None:
    found = read_answer(body(ten(None), outer_id=101), YES)
    assert found == WindowScore(score_ppm=round(math.exp(-12.0) * 1e6), bound_only=True)


def test_a_chance_of_one_is_a_million() -> None:
    found = read_answer(body(ten(0.0)), YES)
    assert found == WindowScore(score_ppm=1_000_000, bound_only=False)


def test_a_list_of_another_length_is_refused() -> None:
    assert isinstance(read_answer(body(ten(-1.0)[:9]), YES), str)


def test_a_token_listed_twice_is_refused() -> None:
    listed = ten(-1.0)
    listed[0] = (listed[1][0], -9.0)
    assert isinstance(read_answer(body(listed), YES), str)


def test_a_logprob_above_zero_or_missing_is_refused() -> None:
    above = ten(-1.0)
    above[0] = (above[0][0], 0.5)
    assert isinstance(read_answer(body(above), YES), str)
    assert isinstance(read_answer(b'{"choices": []}', YES), str)
    assert isinstance(read_answer(b"not json", YES), str)
    assert isinstance(read_answer(b'{"choices": [{"logprobs": null}]}', YES), str)
