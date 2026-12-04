"""A typed answer to a question: only yes or no, as plain ASCII, counts."""

from lamplighter.core import typed_answer


def test_a_typed_answer_is_yes_or_no_in_ascii_in_any_case() -> None:
    assert [typed_answer(t) for t in ("yes", " YES\t", "No", "no ", "")] == [
        "yes",
        "yes",
        "no",
        "no",
        None,
    ]
    # A Cyrillic e looks like a Latin one.
    assert typed_answer("y\u0435s") is None
    assert typed_answer("yes please") is None
