"""Which changed paths can run code once checked out, or change how a diff shows."""

import pytest

from lamplighter.core.checked_out_paths import can_run_code, changes_how_shown

RUNNERS = ("conftest.py",)


@pytest.mark.parametrize(
    "path",
    [
        ".github/workflows/ci.yml",
        "docs/.VSCode/settings.json",
        ".idea/run.xml",
        ".devcontainer/devcontainer.json",
        ".gitmodules",
        ".pre-commit-config.yaml",
        "web/.envrc",
        "MAKEFILE",
        "tools/setup.py",
        "noxfile.py",
        "pyproject.toml",
        "shop/conftest.py",
        "shop/hook.pth",
    ],
)
def test_a_path_a_checkout_runs_can_run_code_and_shows_as_any_other(path: str) -> None:
    assert can_run_code(path, RUNNERS)
    assert not changes_how_shown(path)


@pytest.mark.parametrize("path", [".gitattributes", "sub/.GitAttributes"])
def test_a_path_that_changes_how_the_diff_shows_runs_nothing(path: str) -> None:
    assert changes_how_shown(path)
    assert not can_run_code(path, RUNNERS)


@pytest.mark.parametrize("path", ["shop/sale.py", "github/x.py", "attributes.txt"])
def test_any_other_path_is_neither(path: str) -> None:
    assert not can_run_code(path, RUNNERS)
    assert not changes_how_shown(path)


def test_the_runner_files_are_the_repository_s_own() -> None:
    assert not can_run_code("shop/conftest.py", ())
    assert can_run_code("shop/loader.py", ("loader.py",))
