"""The rollout's notices take their numbers from the rule file."""

import dataclasses

from lamplighter.app.rollout_notices import share_notice, withdrawn_notice
from lamplighter.ports import ReportWhy
from tests.rollout_kit import SECOND
from tests.test_rollout_ticker import the_rule

SHOWN = SECOND[:8]


def test_the_share_is_said_as_the_fewest_runs_in_the_fewest_jobs() -> None:
    assert (
        share_notice(SECOND, 200) == f"Candidate {SHOWN} now runs 1 in 5 of your jobs."
    )
    assert share_notice(SECOND, 250).endswith("runs 1 in 4 of your jobs.")
    assert share_notice(SECOND, 300).endswith("runs 3 in 10 of your jobs.")


def test_each_why_has_its_words_with_the_rule_s_numbers() -> None:
    rule = dataclasses.replace(
        the_rule(), shadow_cost_permille=1500, share_cost_permille=2000
    )
    words: dict[ReportWhy, str] = {
        "failed": "a rehearsal run failed",
        "denied": "a run tried something the safety rules block",
        "limit": "a rehearsal run hit a limit its real run did not",
        "worse": "its checks passed less often than the config in use",
        "too_few_runs": "it did not get enough runs in 28 days",
    }
    for why, said in words.items():
        assert withdrawn_notice(SECOND, why, rule) == (
            f"Candidate {SHOWN} was taken off your jobs: {said}. Nothing else changed."
        )
    assert "more than 1.5 times as much" in withdrawn_notice(SECOND, "cost", rule)
    whole = dataclasses.replace(rule, shadow_cost_permille=2000)
    assert "more than 2 times as much" in withdrawn_notice(SECOND, "cost", whole)
    longer = dataclasses.replace(rule, stage_max_days=40)
    assert "enough runs in 40 days" in withdrawn_notice(SECOND, "too_few_runs", longer)
