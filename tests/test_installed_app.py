"""What changes when the code runs from the installed app, not from a clone."""

import dataclasses
from pathlib import Path

import pytest

from lamplighter.app import launchd, other_version
from lamplighter.app import main as command_line
from lamplighter.app.clone_only import NEEDS_CLONE, needs_clone
from lamplighter.app.code_place import CODE, Build
from lamplighter.app.link import handlers

APP = Path("/Applications/Lamplighter.app")
LABEL = "io.github.atharv6f.lamplighter.service"
HOME = Path("/Users/you")


@pytest.fixture(autouse=True)
def installed(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the code believe it runs from an app."""
    place = dataclasses.replace(CODE, root=APP, build=Build("1.5", 12, "a" * 40))
    for module in (launchd, other_version, command_line, handlers):
        monkeypatch.setattr(module, "CODE", place)


@pytest.mark.parametrize(
    "words",
    [
        ["bench", "ledger"],
        ["audit"],
        ["service", "install"],
        ["service", "update"],
        ["browser", "sign-in", "shop"],
        ["traces", "viewer"],
    ],
)
def test_a_command_for_the_repository_says_so_and_does_nothing(
    words: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # The settings file isn't there, so a command that went on would say that.
    assert command_line.main(["--config", str(tmp_path / "none"), *words]) == 1
    assert capsys.readouterr().err == f"{NEEDS_CLONE}\n"


@pytest.mark.parametrize(
    ("command", "action"),
    [("chat", None), ("service", "status"), ("service", "run"), ("traces", "reset")],
)
def test_the_other_commands_stay(command: str, action: str | None) -> None:
    assert not needs_clone(command, action)


def test_the_app_has_one_agent_with_a_name_of_its_own() -> None:
    assert launchd.agents_of("main") == ("service",)
    assert launchd.label("service") == LABEL
    carried = APP / "Contents/Library/LaunchAgents" / f"{LABEL}.plist"
    assert launchd.plist_path(HOME, "service") == carried


def test_the_pages_that_need_the_repository_are_not_offered() -> None:
    offered = set(handlers.listed_capabilities())
    assert offered == set(handlers.built_capabilities()) - {"self_tests", "experiments"}


def test_git_gets_its_sign_in_from_the_program_that_runs_only_our_code() -> None:
    helper = command_line._token_helper()  # pyright: ignore[reportPrivateUsage]
    assert helper == (str(APP / "Contents/Helpers/lamplighter"), "git-token")


def test_a_service_of_another_version_asks_for_the_app_to_be_opened_again() -> None:
    assert other_version.other_version("main").endswith(
        " Close Lamplighter and open it again."
    )
