"""The rollout's notices: the rule file's numbers, the instance's commands."""

import dataclasses

from lamplighter.app.rollout_notices import (
    code_changed_notice,
    ready_notice,
    share_notice,
    wait_notice,
    withdrawn_notice,
)
from lamplighter.ports import ReportWhy
from tests.rollout_kit import SECOND
from tests.test_rollout_ticker import the_rule

SHOWN = SECOND[:8]


def test_a_ready_candidate_is_named_with_the_commands_to_promote_it() -> None:
    assert ready_notice(SECOND, "main") == (
        f"Candidate {SHOWN} is ready. At the Mac: lamplighter loop show {SHOWN},"
        f" then lamplighter loop promote {SHOWN}."
    )


def test_the_trial_s_notices_name_the_trial_s_commands() -> None:
    # Typed as said, a plain `lamplighter` would act on your own service.
    trial = "lamplighter --config ~/lamplighter-service/trial.toml"
    assert ready_notice(SECOND, "trial") == (
        f"Candidate {SHOWN} is ready. At the Mac: {trial} loop show {SHOWN},"
        f" then {trial} loop promote {SHOWN}."
    )
    assert code_changed_notice(SECOND, "trial").endswith(
        f" {trial} loop try {SHOWN} runs the gate on the new code."
    )
    assert wait_notice(SECOND, 48, "trial") == (
        f"Candidate {SHOWN} will be promoted 48 hours after you first see this,"
        f" unless you type {trial} loop withdraw at the Mac."
    )


def test_the_wait_is_said_as_its_length_and_never_as_an_end_time() -> None:
    # Saved before anyone sees it, the notice cannot know when the wait ends.
    assert wait_notice(SECOND, 24, "main") == (
        f"Candidate {SHOWN} will be promoted 24 hours after you first see this,"
        " unless you type lamplighter loop withdraw at the Mac."
    )
    assert wait_notice(SECOND, 1, "main").startswith(
        f"Candidate {SHOWN} will be promoted 1 hour after you first see this,"
    )


def test_the_share_is_said_as_the_fewest_runs_in_the_fewest_jobs() -> None:
    assert (
        share_notice(SECOND, 200) == f"Candidate {SHOWN} now runs 1 in 5 of your jobs."
    )
    assert share_notice(SECOND, 250).endswith("runs 1 in 4 of your jobs.")
    assert share_notice(SECOND, 300).endswith("runs 3 in 10 of your jobs.")


def test_each_why_has_its_words_with_the_rule_s_numbers() -> None:
    rule = dataclasses.replace(
        the_rule(), shadow_cost_permille=1500, share_cost_per_pass_permille=2000
    )
    words: dict[ReportWhy, str] = {
        "failed": "a rehearsal run failed",
        "denied": "a run tried something the safety rules block",
        "limit": "a rehearsal run hit a limit its real run did not",
        "worse": "its checks passed less often than the config in use",
        "too_few_runs": "it did not get enough runs in 28 days",
    }
    for why, said in words.items():
        assert withdrawn_notice(SECOND, why, "shadow", rule) == (
            f"Candidate {SHOWN} was taken off your jobs: {said}. Nothing else changed."
        )
    assert withdrawn_notice(SECOND, "cost", "shadow", rule) == (
        f"Candidate {SHOWN} was taken off your jobs: its rehearsals cost more"
        " than 1.5 times as much as the real runs that finished. Nothing else"
        " changed."
    )
    assert withdrawn_notice(SECOND, "cost", "share", rule) == (
        f"Candidate {SHOWN} was taken off your jobs: it cost more than 2 times"
        " as much for each run that passed. Nothing else changed."
    )
    tripwire = dataclasses.replace(rule, share_tripwire_runs=6, share_tripwire_fails=2)
    assert withdrawn_notice(SECOND, "tripwire", "share", tripwire) == (
        f"Candidate {SHOWN} was taken off your jobs: 2 of its first 6 checked"
        " jobs failed. Nothing else changed."
    )
    longer = dataclasses.replace(rule, stage_max_days=40)
    assert "enough runs in 40 days" in withdrawn_notice(
        SECOND, "too_few_runs", "shadow", longer
    )
    # A share report can come before its days run out, so it names no days.
    assert withdrawn_notice(SECOND, "too_few_runs", "share", longer) == (
        f"Candidate {SHOWN} was taken off your jobs: it did not get enough"
        " checked jobs to compare with the config in use. Nothing else changed."
    )
