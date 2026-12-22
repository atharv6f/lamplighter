"""Coding sessions find each repository's values by its name."""

import dataclasses
from pathlib import Path

import pytest

from lamplighter.app.code_settings import CodeSettings, rules_of_repo
from lamplighter.app.repo_map import RepoMap
from lamplighter.ports import joined_name, repos_in
from tests.test_coding_build import coded

GARDEN = "made-up/garden"


@pytest.fixture
def code(tmp_path: Path) -> CodeSettings:
    settings = coded(tmp_path, "2.57.0").code
    assert settings is not None
    return settings


def test_the_settings_repositories_are_listed_and_found(code: CodeSettings) -> None:
    paths = RepoMap(code, lambda repo, _: repo.path)
    assert dict(paths) == {"shop": code.repos[0].path}
    assert len(paths) == 1


def test_one_on_github_is_found_by_its_name_and_never_listed(
    code: CodeSettings,
) -> None:
    remotes = RepoMap(code, lambda repo, _: repo.remote)
    assert remotes[GARDEN] == "https://github.com/made-up/garden.git"
    # The settings' own repository names no remote.
    assert list(remotes) == [] and "shop" not in remotes
    # A name only GitHub could tell has no folder and no branch of ours.
    assert GARDEN not in RepoMap(code, lambda repo, _: repo.path)
    assert GARDEN not in RepoMap(code, lambda repo, _: repo.default_branch)


@pytest.mark.parametrize(
    "name", ["garden", "a/b/c", "made-up/..", "-x/garden", "made-up/", "a b/c", ""]
)
def test_what_is_no_name_on_github_is_not_found(code: CodeSettings, name: str) -> None:
    assert name not in RepoMap(code, lambda repo, _: repo.remote)


def test_several_on_github_are_found_together_with_no_one_place_to_push(
    code: CodeSettings,
) -> None:
    both = joined_name((GARDEN, "made-up/fence"))
    assert RepoMap(code, rules_of_repo)[both].repo == both
    assert both not in RepoMap(code, lambda repo, _: repo.remote)
    assert both not in RepoMap(code, lambda repo, _: repo.github)
    # In another order it would be a second copy's name of the same ones.
    turned = "+".join(reversed(repos_in(both)))
    assert turned not in RepoMap(code, rules_of_repo)
    # One in the settings has a folder of its own, so it is joined to none.
    assert f"{GARDEN}+shop" not in RepoMap(code, rules_of_repo)


def test_nothing_is_claimed_of_a_repository_only_named(code: CodeSettings) -> None:
    rules = RepoMap(code, rules_of_repo)[GARDEN]
    assert (rules.repo, rules.command, rules.env) == (GARDEN, (), "none")
    assert (rules.protected, rules.runner_files) == ((), ())
    # Your caps are set beside a repository's entry, which this one lacks.
    assert (rules.max_lines, rules.max_files) == (None, None)
    capped = RepoMap(code, rules_of_repo)["shop"]
    assert (capped.max_lines, capped.max_files) == (400, 20)
    loose = dataclasses.replace(code, repos=())
    assert dict(RepoMap(loose, rules_of_repo)) == {}
