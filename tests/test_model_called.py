"""Finding the model you mean by what you call it."""

import pytest

from lamplighter.core.model_called import NOT_ONE_MODEL, NamedModel, model_called

OPUS = NamedModel("frontier", "Claude Opus 5.6")
LONG = NamedModel("long", "Claude Opus 5.6 Long")
QWEN = NamedModel("local", "Qwen4 35B")
MODELS = (OPUS, LONG, QWEN)


@pytest.mark.parametrize(
    ("words", "found"),
    [
        ("Qwen4 35B", QWEN),
        ("qwen 4", QWEN),
        ("local", QWEN),
        # A whole name, though it begins another's.
        ("claude opus 5.6", OPUS),
        ("Opus 5.6 Long", LONG),
    ],
)
def test_a_model_is_found_by_its_name_or_part_of_it(
    words: str, found: NamedModel
) -> None:
    assert model_called(words, MODELS) == found


@pytest.mark.parametrize("words", ["Opus", "Made-up 9", "?"])
def test_words_that_fit_two_models_or_none_name_those_there_are(words: str) -> None:
    models = "Claude Opus 5.6, Claude Opus 5.6 Long, Qwen4 35B"
    assert model_called(words, MODELS) == NOT_ONE_MODEL.format(
        words=words, models=models
    )


def test_words_with_no_letter_in_them_are_no_model_even_with_one_there_is() -> None:
    assert model_called("?", (OPUS,)) == NOT_ONE_MODEL.format(
        words="?", models="Claude Opus 5.6"
    )


def test_with_no_models_none_is_named() -> None:
    assert model_called("Opus", ()) == NOT_ONE_MODEL.format(words="Opus", models="none")
