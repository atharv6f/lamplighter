"""Tests for the sentence a run's end is shown with."""

import re
from pathlib import Path

from lamplighter.core.link.run_end_words import run_end_words
from lamplighter.core.next_move import REPEATED_CALL
from lamplighter.core.shadow_report import SHADOW_BUDGET

_CORE = Path(__file__).parents[2] / "src" / "lamplighter" / "core"


def test_the_day_s_cap_says_what_stopped_it_and_where_the_cap_is() -> None:
    assert run_end_words("daily_cap") == (
        "Stopped at the day's cap. The cap is in Settings, under Usage."
    )


def test_a_failed_model_call_names_its_kind_in_words() -> None:
    assert run_end_words("model_invalid_input") == (
        "The model call failed: invalid input."
    )


def test_a_detail_with_no_sentence_is_given_as_saved() -> None:
    assert run_end_words("It reached its step limit.") == "It reached its step limit."


def test_every_detail_the_harness_ends_a_run_with_has_a_sentence() -> None:
    # The codes written where a run's end is made, and those made from a
    # name: each limit's, and the two kept as names.
    written = {
        found
        for path in _CORE.rglob("*.py")
        for found in re.findall(r'EndRun\(\s*"\w+",\s*"(\w+)"', path.read_text())
    }
    limits = {"steps", "seconds", "tokens", "micro_dollars"}
    named = {REPEATED_CALL, SHADOW_BUDGET, "workspace"}
    assert "daily_cap" in written
    for detail in written | limits | named:
        assert run_end_words(detail) != detail, detail
