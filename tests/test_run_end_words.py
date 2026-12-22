"""Why a run ended early, in plain words, for a check that never ran."""

import pytest

from lamplighter.core.check_step import not_run_verdict
from lamplighter.core.run_end_words import why_it_ended
from lamplighter.core.run_spec import CLAIMS_REF
from lamplighter.core.run_view import RunReason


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
