"""Why a run ended early, in plain words, for a check that never ran."""

import re
from pathlib import Path

import pytest

from lamplighter.core.check_step import not_run_verdict
from lamplighter.core.next_move import CALLS_REFUSED, REPEATED_CALL
from lamplighter.core.run_end_words import why_it_ended
from lamplighter.core.run_spec import CLAIMS_REF
from lamplighter.core.run_view import RunReason
from lamplighter.core.shadow_report import SHADOW_BUDGET

_CORE = Path(__file__).parents[1] / "src" / "lamplighter" / "core"


def test_a_run_no_model_could_answer_says_so_in_words() -> None:
    verdict = not_run_verdict(CLAIMS_REF, "failed", "no_model")
    (evidence,) = verdict.evidence
    assert evidence.text == (
        "The check did not run: the run ended because no model could answer."
    )


def test_any_failure_of_the_model_reads_as_one() -> None:
    for kind in ("model_timeout", "model_overloaded", "model_made_up_kind"):
        assert why_it_ended("failed", kind) == "the model did not answer"


@pytest.mark.parametrize(
    ("reason", "words"),
    [
        ("limit", "it reached a limit"),
        ("cancelled", "you stopped it"),
        ("failed", "it failed"),
    ],
)
def test_a_detail_with_no_words_of_its_own_is_said_by_its_reason(
    reason: RunReason, words: str
) -> None:
    assert why_it_ended(reason, "made_up_detail") == words
    assert "_" not in words


def test_every_detail_the_harness_ends_a_run_with_has_words_of_its_own() -> None:
    # The codes written where a run's end is made, and those made from a
    # name: each limit's, and the ones kept as names. A code missing from
    # the table would read only as its reason, as "it failed".
    written = {
        found
        for path in _CORE.rglob("*.py")
        for found in re.findall(r'EndRun\(\s*"\w+",\s*"(\w+)"', path.read_text())
    }
    limits = {"steps", "seconds", "tokens", "micro_dollars"}
    named = {REPEATED_CALL, CALLS_REFUSED, SHADOW_BUDGET, "workspace"}
    assert "daily_cap" in written
    for detail in written | limits | named:
        assert why_it_ended("failed", detail) != "it failed", detail
