"""The `run_tests` tool: what it runs on, what it gives, and how it stops."""

import asyncio
import dataclasses
import os
from pathlib import Path

import pytest

from lamplighter.adapters.coding_tools import NOT_SAVED, CodingTools
from lamplighter.adapters.in_memory import InMemoryTestRunner, InMemoryWorkspace
from lamplighter.ports import (
    Failure,
    JsonObject,
    LinesSeen,
    TestJob,
    TestReport,
    TestsOnTree,
    ToolResult,
    rules_hash,
)
from tests.waiting_clock import settle
from tests.workspace_kit import CODE_RULES, NOW, REPOS, code_request, made, run, saved

PASSED = TestReport("exited", 0, "1 passed in 0.10s", None, 100)
FAILED = TestReport("exited", 1, "1 failed in 0.10s", None, 100)


class Copy:
    """A made-up copy of the shop, a runner that answers with `report`, and the tool."""

    def __init__(self, folder: Path, report: TestReport | None) -> None:
        self.workspace = InMemoryWorkspace(folder, REPOS, {"shop": CODE_RULES})
        self.folder = Path(
            made(run(self.workspace.create("w1", code_request(), NOW))).folder
        )
        self.runner = InMemoryTestRunner(lambda job: report)
        self.tools = CodingTools(
            self.workspace, self.runner, "w1", CODE_RULES, 30_000, None
        )

    def write(self, path: str, text: str) -> None:
        (self.folder / path).parent.mkdir(parents=True, exist_ok=True)
        (self.folder / path).write_text(text)

    def save(self) -> str | None:
        return saved(run(self.workspace.diff("w1", NOW))).commit

    def tests(self) -> ToolResult:
        result = run(self.tools.call("run_tests", {}))
        assert isinstance(result, ToolResult), result
        return result


def test_tests_that_pass_give_pass_with_their_output_on_its_own_line(
    tmp_path: Path,
) -> None:
    copy = Copy(tmp_path, PASSED)
    copy.write("shop/prices.py", "def total(items):\n    return sum(items) or 0\n")
    tree = saved(run(copy.workspace.diff("w1", NOW))).tree
    assert tree is not None
    result = copy.tests()
    assert (result.is_error, result.effect) == (False, "none")
    lines = result.text.split("\n")
    assert lines[:2] == ["Tests: pass.", "1 passed in 0.10s"]
    assert "The change is 2 lines in 1 file." in lines
    # The harness keeps what the footer names, on the save's tree.
    assert result.tests == TestsOnTree(
        tree, rules_hash(CODE_RULES), "pass", True, None, 0
    )


def test_the_lines_no_test_ran_are_kept_for_the_footer(tmp_path: Path) -> None:
    seen = (LinesSeen("shop/prices.py", (2,), ()),)
    copy = Copy(tmp_path, dataclasses.replace(PASSED, seen=seen))
    copy.write("shop/prices.py", "def total(items):\n    return 0\n")
    copy.save()
    result = copy.tests()
    assert result.tests is not None
    assert (result.tests.missed, result.tests.missed_files) == (
        ("shop/prices.py 2",),
        1,
    )


def test_the_tests_run_on_the_newest_save_with_its_changed_python_files(
    tmp_path: Path,
) -> None:
    copy = Copy(tmp_path, PASSED)
    copy.write("shop/prices.py", "def total(items):\n    return 0\n")
    copy.write("shop/notes.txt", "A made-up note.\n")
    (copy.folder / "shop" / "__init__.py").unlink()
    copy.save()
    copy.write("shop/tax.py", "RATE = 0.2\n")
    copy.write("shop/Rates.PY", "RATE = 0.1\n")
    commit = copy.save()
    assert commit is not None
    copy.tests()
    changed = ("shop/Rates.PY", "shop/prices.py", "shop/tax.py")
    assert copy.runner.jobs == [TestJob("w1", commit, CODE_RULES, changed)]


def test_tests_that_fail_give_fail_as_an_answer_and_not_an_error(
    tmp_path: Path,
) -> None:
    copy = Copy(tmp_path, FAILED)
    copy.write("shop/prices.py", "def total(items):\n    return 0\n")
    copy.save()
    result = copy.tests()
    assert result.text.startswith("Tests: fail.\n1 failed in 0.10s")
    assert not result.is_error


def test_a_change_to_a_protected_path_fails_and_runs_no_test(tmp_path: Path) -> None:
    copy = Copy(tmp_path, PASSED)
    copy.write("tests/test_prices.py", "def test_total():\n    pass\n")
    copy.save()
    result = copy.tests()
    assert result.text == (
        "Tests: fail.\ntests/test_prices.py is protected and was changed."
    )
    assert result.tests is not None
    assert (result.tests.outcome, result.tests.started) == ("fail", False)
    assert copy.runner.jobs == []


def test_a_copy_never_saved_has_nothing_to_test(tmp_path: Path) -> None:
    copy = Copy(tmp_path, PASSED)
    result = copy.tests()
    assert (result.text, result.is_error) == (NOT_SAVED, True)
    assert copy.runner.jobs == []


def test_a_copy_the_workspace_does_not_know_is_its_failure(tmp_path: Path) -> None:
    copy = Copy(tmp_path, PASSED)
    tools = CodingTools(copy.workspace, copy.runner, "w2", CODE_RULES, 30_000, None)
    result = run(tools.call("run_tests", {}))
    assert isinstance(result, Failure)
    assert result.kind == "conflict"


@pytest.mark.parametrize("arguments", [{"only": "tests"}, {"tests": []}])
def test_any_argument_is_refused_before_the_tests_run(
    tmp_path: Path, arguments: JsonObject
) -> None:
    copy = Copy(tmp_path, PASSED)
    copy.save()
    result = run(copy.tools.call("run_tests", arguments))
    assert isinstance(result, ToolResult)
    assert result.is_error
    assert copy.runner.jobs == []


def test_tests_cancelled_while_they_run_give_no_value(tmp_path: Path) -> None:
    copy = Copy(tmp_path, None)
    copy.write("shop/prices.py", "def total(items):\n    return 0\n")
    copy.save()

    async def scene() -> None:
        task = asyncio.create_task(copy.tools.call("run_tests", {}))
        await settle()
        assert len(copy.runner.jobs) == 1
        task.cancel()
        await settle()
        assert task.cancelled()

    asyncio.run(scene())


def test_a_refused_save_fails_with_its_problem_and_names_no_tree(
    tmp_path: Path,
) -> None:
    copy = Copy(tmp_path, PASSED)
    os.symlink("../../outside", copy.folder / "shop" / "out")
    copy.save()
    result = copy.tests()
    assert result.text == (
        "Tests: fail.\nThe tree holds a link that leaves it at shop/out."
    )
    assert result.tests is None
    assert copy.runner.jobs == []
