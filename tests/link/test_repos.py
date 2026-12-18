"""Saving and removing a repository: the plan, the file it writes, what is held."""

import asyncio
from pathlib import Path

import pytest

from lamplighter.app.link.act_runner import Plan, Written
from lamplighter.app.link.repos import CODING_OFF, remove_plan, repos_mark, save_plan
from lamplighter.app.link.wire_repos import RepoParts
from lamplighter.core.link import Difference
from lamplighter.core.link.repo_lines import repo_lines
from lamplighter.ports import Failure
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    MarkedText,
    Repo,
    RepoRemoveParams,
    RepoRemoveReturns,
    RepoSaveParams,
    RepoSaveReturns,
)
from tests.repos_kit import Home, held_code, repo

REMOTE = "https://git.example.org/shop.git"


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Home:
    return Home(tmp_path, monkeypatch)


def saving(asked: Repo, rev: str = "a-mark-shown") -> RepoSaveParams:
    """Give the params of a save of `asked`, as a client sends them."""
    return RepoSaveParams(repo=asked, rev=rev, request_id="made-up-request")


def removing(name: str) -> RepoRemoveParams:
    """Give the params of a removal of `name`, as a client sends them."""
    return RepoRemoveParams(name=name, request_id="made-up-request")


def written(plan: Plan | Refusal | Failure) -> object:
    """Make the plan's write, and give what it gives."""
    assert isinstance(plan, Plan) and isinstance(plan.way, Written), plan
    write = plan.way.write

    async def made() -> object:
        return await write()

    return asyncio.run(made())


def test_a_new_repository_is_one_difference_and_each_thing_it_adds(
    home: Home,
) -> None:
    asked = repo("shop", remote=REMOTE, test_seconds=600)
    plan = save_plan(home.parts(), saving(asked, rev="seen"))
    assert isinstance(plan, Plan)
    assert plan.differences == (
        Difference("repo", None, "shop"),
        Difference("path", None, "~/code/shop"),
        Difference("default_branch", None, "main"),
        Difference("remote", None, REMOTE),
        Difference("test_command", None, ["make", "check"]),
        Difference("test_seconds", None, 600),
    )
    assert (plan.state, plan.shown) == (repos_mark(home.settings.read_text()), "seen")
    assert plan.statement == repo_lines("shop", plan.differences)


def test_a_changed_repository_differs_only_in_what_changed(home: Home) -> None:
    asked = repo(
        "notes-app",
        path=str(home.notes),
        test_command=("make", "test"),
        test_seconds=300,
    )
    plan = save_plan(home.parts(), saving(asked))
    assert isinstance(plan, Plan)
    # The folder is the one the file names, written another way.
    assert plan.differences == (Difference("test_seconds", 900, 300),)


def test_a_save_is_written_then_held(home: Home) -> None:
    parts = home.parts()
    answer = written(save_plan(parts, saving(repo("shop"))))
    assert answer == RepoSaveReturns(at_pos=0)
    code = held_code(parts)
    assert code is not None and [each.name for each in code.repos] == [
        "notes-app",
        "shop",
    ]
    assert code == home.code()


def test_a_save_that_changes_nothing_writes_nothing(home: Home) -> None:
    parts = home.parts()
    before = home.settings.read_text()
    same = repo("notes-app", test_command=("make", "test"), path="~/code/notes-app")
    plan = save_plan(parts, saving(same))
    assert isinstance(plan, Plan) and plan.differences == ()
    held = held_code(parts)
    assert written(plan) == RepoSaveReturns(at_pos=0)
    assert home.settings.read_text() == before
    assert held_code(parts) is held


def test_a_repository_the_settings_refuse_is_bad_repo_and_nothing_changes(
    home: Home,
) -> None:
    parts = home.parts()
    before = home.settings.read_text()
    held = held_code(parts)
    answer = written(save_plan(parts, saving(repo("shop", test_command=()))))
    assert isinstance(answer, Refusal) and answer.reason == "bad_repo"
    assert "test_command" in answer.message.text
    assert home.settings.read_text() == before and held_code(parts) is held


def test_a_settings_file_that_does_not_read_is_bad_repo(home: Home) -> None:
    parts = home.parts()
    home.settings.write_text("[code\n")
    for plan in (
        save_plan(parts, saving(repo())),
        remove_plan(parts, removing("notes-app")),
    ):
        assert isinstance(plan, Refusal) and plan.reason == "bad_repo"
        assert "is not TOML that can be read" in plan.message.text


def test_a_settings_file_that_cannot_be_read_is_bad_repo(home: Home) -> None:
    parts = home.parts()
    home.settings.unlink()
    for plan in (
        save_plan(parts, saving(repo())),
        remove_plan(parts, removing("notes-app")),
    ):
        assert isinstance(plan, Refusal) and plan.reason == "bad_repo"
        assert "could not be read" in plan.message.text


def test_with_coding_sessions_off_a_change_is_refused_before_the_file_is_read(
    home: Home,
) -> None:
    # Nothing would take the change up until a restart, so nothing is
    # written, even to a file that would not read.
    parts = RepoParts(home.settings, None)
    home.settings.write_text("[code\n")
    for plan in (
        save_plan(parts, saving(repo())),
        remove_plan(parts, removing("notes-app")),
    ):
        assert isinstance(plan, Refusal) and plan.reason == "bad_repo"
        assert plan.message.text == CODING_OFF
    assert home.settings.read_text() == "[code\n"


def test_a_removal_is_written_then_held(home: Home) -> None:
    parts = home.parts()
    answer = written(remove_plan(parts, removing("notes-app")))
    assert answer == RepoRemoveReturns(at_pos=0)
    code = held_code(parts)
    assert code is not None and code.repos == ()
    assert "notes-app" not in home.settings.read_text()


def test_a_removal_of_one_not_named_is_done_with_nothing_written(
    home: Home,
) -> None:
    parts = home.parts()
    before = home.settings.read_text()
    held = held_code(parts)
    assert written(remove_plan(parts, removing("shop"))) == RepoRemoveReturns(at_pos=0)
    assert home.settings.read_text() == before and held_code(parts) is held


def test_a_repeat_after_a_kill_ends_the_same(home: Home) -> None:
    # The file was written and the act not yet noted when the service was
    # killed: the same act again finds its own end state.
    parts = home.parts()
    written(save_plan(parts, saving(repo("shop"))))
    after = home.settings.read_text()
    again = save_plan(home.parts(), saving(repo("shop")))
    assert isinstance(again, Plan) and again.differences == ()
    assert written(again) == RepoSaveReturns(at_pos=0)
    assert home.settings.read_text() == after
    written(remove_plan(parts, removing("shop")))
    removed = home.settings.read_text()
    assert written(remove_plan(parts, removing("shop"))) == RepoRemoveReturns(at_pos=0)
    assert home.settings.read_text() == removed


def test_the_mark_moves_with_the_code_table_and_only_with_it(home: Home) -> None:
    text = home.settings.read_text()
    assert repos_mark(text) == repos_mark(text + "\n# A made-up note.\n")
    assert repos_mark(text) != repos_mark(text.replace("make", "just"))
    # A file that does not read has a mark of its own, which a fix moves.
    assert repos_mark("[code\n") != repos_mark("[code]\n")


def test_the_lines_mark_every_value_you_typed_as_yours() -> None:
    differences = (
        Difference("repo", None, "shop"),
        Difference("path", None, "~/code/shop"),
        Difference("remote", REMOTE, None),
        Difference("test_command", None, ["make", "check"]),
        Difference("test_seconds", 900, 600),
    )
    lines = repo_lines("shop", differences)
    assert [(line.text, line.source) for line in lines] == [
        ("Add a repository coding sessions may copy:", "harness"),
        ("shop", "you"),
        ("It is copied from this folder:", "harness"),
        ("~/code/shop", "you"),
        ("A copy can no longer push anywhere.", "harness"),
        ("A change is judged by running these tests:", "harness"),
        ("make check", "you"),
        ("Its tests may run for 10 minutes.", "harness"),
    ]
    assert all(isinstance(line, MarkedText) for line in lines)


@pytest.mark.parametrize(
    ("seconds", "said"),
    [(60, "1 minute"), (90, "90 seconds"), (3600, "60 minutes")],
)
def test_the_tests_time_is_said_in_minutes_when_it_is_whole(
    seconds: int, said: str
) -> None:
    (line,) = repo_lines("shop", (Difference("test_seconds", 900, seconds),))
    assert line.text == f"Its tests may run for {said}."
