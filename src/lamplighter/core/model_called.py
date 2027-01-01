"""Which of your models you mean by what you call it. Pure.

The settings name a model by a short name of their own, such as `local`. You call
it by the name the app shows, or by part of that, so a chat has to find the one.
"""

from collections.abc import Sequence
from dataclasses import dataclass

NOT_ONE_MODEL = "No one model is called {words}. The models: {models}."


@dataclass(frozen=True, slots=True)
class NamedModel:
    """A model of the settings: its name there, and the one the app shows for it."""

    name: str
    shown: str


def model_called(words: str, models: Sequence[NamedModel]) -> NamedModel | str:
    """Give the one model called so, or say which there are.

    A whole name wins over a part of one, so a model whose name begins another's
    can still be named.
    """
    asked = _letters(words)
    whole = [each for each in models if asked in (_letters(each.name), _shown(each))]
    part = [each for each in models if asked and asked in _shown(each)]
    for found in (whole, part):
        if len(found) == 1:
            return found[0]
    shown = ", ".join(each.shown for each in models) or "none"
    return NOT_ONE_MODEL.format(words=words, models=shown)


def _shown(model: NamedModel) -> str:
    return _letters(model.shown)


def _letters(text: str) -> str:
    # "Qwen 4", "qwen4" and "Qwen-4" are one name to the person who says it.
    return "".join(char for char in text.lower() if char.isalnum())
