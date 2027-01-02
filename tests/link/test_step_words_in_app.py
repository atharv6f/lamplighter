"""The Mac app has words for every step the service names."""

import re
from pathlib import Path

from lamplighter.core.link.project_step import LABELS, OPENED_ACCOUNT

_PHRASES = (
    Path(__file__).parents[2] / "mac/Sources/Core/Words/StepPhrases.swift"
).read_text(encoding="utf-8")


def test_the_app_has_words_for_every_step_label() -> None:
    # A label with no words is shown by its tool's name: "Ask you you".
    named = set(re.findall(r'"(\w+)": StepPhrase\(', _PHRASES))
    assert {*LABELS.values(), OPENED_ACCOUNT} <= named
