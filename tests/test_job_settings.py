"""Whether the settings hold the repository and the model a job names."""

import dataclasses

import pytest

from lamplighter.core.job_settings import CodeRepos, model_problem, repo_problem
from tests.model_samples import PROFILE
from tests.schedule_kit import job

PROFILES = {
    "far": PROFILE,
    "near": dataclasses.replace(PROFILE, stays_on_mac=True),
    "no-tools": dataclasses.replace(PROFILE, tool_calls=False),
}


@pytest.mark.parametrize(
    ("code", "repos", "said"),
    [
        (None, None, None),
        ("shop", ("garden", "shop"), None),
        ("shop", ("garden",), "which is not in your settings' repositories"),
        ("shop", (), "which is not in your settings' repositories"),
        ("shop", None, "your settings have no [code] table"),
    ],
)
def test_a_job_codes_only_in_a_repository_of_the_settings(
    code: str | None, repos: CodeRepos, said: str | None
) -> None:
    found = repo_problem(dataclasses.replace(job(), code=code), repos)
    assert found is None if said is None else said in str(found)


@pytest.mark.parametrize(
    ("model", "kept_here", "said"),
    [
        (None, True, None),
        ("far", False, None),
        ("near", True, None),
        ("far", True, "is elsewhere"),
        ("gone", False, "is not in your settings"),
        ("no-tools", False, "cannot call tools"),
    ],
)
def test_a_job_runs_only_on_a_model_that_can_do_its_work(
    model: str | None, kept_here: bool, said: str | None
) -> None:
    found = model_problem(
        dataclasses.replace(job(), model=model, kept_here=kept_here), PROFILES
    )
    assert found is None if said is None else said in str(found)
