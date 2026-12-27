"""search_files: what grep and find give the model, and the commands they run."""

import asyncio
import os
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters import FakeExecutor
from lamplighter.adapters.builtin_tools import HIDDEN_NAMES
from lamplighter.ports import Command, ExecResult, Failure, JsonObject, ToolResult
from tests.builtin_kit import settings_for, tools_on


@pytest.fixture
def work(tmp_path: Path) -> Path:
    folder = tmp_path / "work"
    (folder / "sub").mkdir(parents=True)
    (folder / ".git").mkdir()
    (folder / "a:b.txt").write_text("needle one\nplain\nneedle two\n")
    (folder / "sub" / "c.py").write_text("x = 'needle'\n")
    (folder / ".git" / "config").write_text("needle in git\n")
    (folder / "bin.dat").write_bytes(b"needle\x00\x01\n")
    return folder.resolve()


def search(work: Path, **arguments: Any) -> ToolResult:
    given: JsonObject = dict(arguments)
    result = asyncio.run(tools_on(work).call("search_files", given))
    assert isinstance(result, ToolResult), result
    assert result.effect == "none"
    return result


def said(text: str, is_error: bool = False) -> ToolResult:
    return ToolResult(text, is_error, "none")


def test_matches_come_with_their_counts_sorted_by_path_and_line(work: Path) -> None:
    (work / "sub" / "b.md").write_text("no\nneedle\n")
    assert search(work, pattern="needle") == said(
        "4 matching lines in 3 files.\n"
        "a:b.txt:1: needle one\n"
        "a:b.txt:3: needle two\n"
        "sub/b.md:2: needle\n"
        "sub/c.py:1: x = 'needle'"
    )


def test_a_glob_a_path_and_an_extended_pattern_narrow_the_search(work: Path) -> None:
    assert search(work, pattern="needle", glob="*.py") == said(
        "1 matching lines in 1 files.\nsub/c.py:1: x = 'needle'"
    )
    assert search(work, pattern="ne+dle (one|two)", path="a:b.txt") == said(
        "2 matching lines in 1 files.\na:b.txt:1: needle one\na:b.txt:3: needle two"
    )
    assert search(work, pattern="needle", path=str(work / "sub")).text.startswith(
        "1 matching lines in 1 files."
    )


def test_no_match_and_a_pattern_grep_refuses(work: Path) -> None:
    assert search(work, pattern="no-such-text") == said("No matches.")
    refused = search(work, pattern="(")
    assert refused.is_error
    assert refused.text.startswith("The search failed: ")
    # GNU grep names the pattern and the Mac's grep does not, but both say
    # it was grep that refused.
    assert "grep: " in refused.text.removeprefix("The search failed: ")


def test_a_long_line_is_given_up_to_five_hundred_characters(work: Path) -> None:
    (work / "long.txt").write_text("needle" + "x" * 1_000 + "\n")
    lines = search(work, pattern="needle", path="long.txt").text.split("\n")
    assert lines[1] == "long.txt:1: " + ("needle" + "x" * 1_000)[:500]


def test_names_are_listed_sorted_and_star_lists_a_folder(work: Path) -> None:
    assert search(work, pattern="*.py", target="names") == said("1 files.\nsub/c.py")
    assert search(work, pattern="*", target="names", path="sub") == said(
        "1 files.\nsub/c.py"
    )
    assert search(work, pattern="*", target="names") == said(
        "3 files.\na:b.txt\nbin.dat\nsub/c.py"
    )
    assert search(work, pattern="*.md", target="names") == said("No files match.")


def test_refusals_of_the_arguments(work: Path) -> None:
    assert search(work, pattern="x", target="names", glob="*.py") == said(
        "glob and around are for the target content only. Put the name pattern in"
        " pattern.",
        True,
    )
    assert search(work, pattern="x", target="names", around=2).is_error
    for around in (-1, 11, True, "2"):
        assert search(work, pattern="needle", around=around) == said(
            "around is a whole number from 0 to 10.", True
        )
    assert search(work, pattern="x", path="../x") == said(
        "The path ../x leaves the work folder. File tools work only inside it.", True
    )
    assert search(work, pattern=7).is_error


DONE = ExecResult(1, None, b"", False, False, False)


def recorded(work: Path, answer: ExecResult = DONE, **arguments: Any) -> Command:
    fake = FakeExecutor(work, lambda command: answer)
    given: JsonObject = dict(arguments)
    asyncio.run(tools_on(work, executor=fake).call("search_files", given))
    (command,) = fake.commands
    return command


@pytest.mark.parametrize("pattern", ["-rf /", 'it\'s "quoted"', "$(touch x)"])
def test_the_pattern_is_one_item_of_the_argument_list(work: Path, pattern: str) -> None:
    command = recorded(work, pattern=pattern, path="sub")
    assert command.argv == (
        "/usr/bin/grep", "-rnHIE", "--null", "--exclude-dir=.git",
        "--exclude-dir=node_modules", "--exclude-dir=.venv",
        "--exclude-dir=__pycache__", "-e", pattern, "--", "./sub",
    )  # fmt: skip
    names = recorded(work, pattern=pattern, target="names")
    assert names.argv == (
        "/usr/bin/find", ".", "-name", ".git", "-prune", "-o",
        "-name", "node_modules", "-prune", "-o", "-name", ".venv", "-prune", "-o",
        "-name", "__pycache__", "-prune", "-o",
        "-type", "f", "-name", pattern, "-print",
    )  # fmt: skip


def test_the_command_reads_only_in_the_work_folder_with_six_variables(
    work: Path,
) -> None:
    command = recorded(work, pattern="x", glob="*.md")
    settings = settings_for(work)
    assert "--include=*.md" in command.argv
    assert (command.cwd, command.profile) == (str(work), "read_only")
    assert (command.wall_ms, command.capture_bytes) == (30_000, 8_388_608)
    assert command.env == {
        "PATH": "/usr/bin:/bin",
        "HOME": f"{settings.scratch_dir}/home",
        "TMPDIR": f"{settings.scratch_dir}/tmp",
        "TMPPREFIX": f"{settings.scratch_dir}/tmp/zsh",
        "LANG": "en_US.UTF-8",
        "TERM": "dumb",
        "NO_COLOR": "1",
    }


def run_on_fake(work: Path, answer: ExecResult | Failure, **arguments: Any) -> object:
    fake = FakeExecutor(work, lambda command: answer)
    given: JsonObject = dict(arguments)
    return asyncio.run(tools_on(work, executor=fake).call("search_files", given))


def test_the_time_limit_and_the_capture_limit(work: Path) -> None:
    timed_out = ExecResult(None, 9, b"./a\x001:x\n", False, True, False)
    assert run_on_fake(work, timed_out, pattern="x") == said(
        "The search took longer than 30 seconds and was stopped. Narrow the path or"
        " the pattern.",
        True,
    )
    full = ExecResult(None, 9, b"./a\x001:one\n./b\x002:half a li", True, False, False)
    assert run_on_fake(work, full, pattern="x") == said(
        "1 matching lines in 1 files.\na:1: one\n[The search output passed 8388608"
        " bytes and was stopped. Narrow the path or the pattern.]"
    )
    names = ExecResult(None, 9, b"./a.md\n./b.md\n./half", True, False, False)
    assert run_on_fake(work, names, pattern="*", target="names") == said(
        "2 files.\na.md\nb.md\n[The search output passed 8388608 bytes and was"
        " stopped. Narrow the path or the pattern.]"
    )


def test_a_message_among_the_records_is_left_out(work: Path) -> None:
    output = b"./a\x001:one\ngrep: ./x: Permission denied\n./b\x002:two\n"
    answer = ExecResult(2, None, output, False, False, False)
    assert run_on_fake(work, answer, pattern="x") == said(
        "2 matching lines in 2 files.\na:1: one\nb:2: two\n"
        "[Some files could not be read.]"
    )
    failed = ExecResult(2, None, b"grep: ./x: No such file\n", False, False, False)
    assert run_on_fake(work, failed, pattern="x") == said(
        "The search failed: grep: ./x: No such file", True
    )


def test_a_failure_of_the_executor_is_passed_on(work: Path) -> None:
    gone = Failure(kind="unavailable", effect="none", message="No wall.", source="t")
    assert run_on_fake(work, gone, pattern="x") == gone


def test_a_cancelled_search_gives_no_value(work: Path) -> None:
    # grep waits on a named pipe that nobody writes to.
    os.mkfifo(work / "pipe")

    async def scene() -> None:
        task = asyncio.create_task(
            tools_on(work).call("search_files", {"pattern": "x", "path": "pipe"})
        )
        await asyncio.sleep(0.3)
        assert not task.done()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scene())


def test_matches_are_sorted_by_path_and_then_by_line_number(work: Path) -> None:
    output = b"./b\x002:x\n./a\x0010:y\n./a\x009:z\n"
    answer = ExecResult(0, None, output, False, False, False)
    assert run_on_fake(work, answer, pattern="x") == said(
        "3 matching lines in 2 files.\na:9: z\na:10: y\nb:2: x"
    )


@pytest.mark.parametrize("where", ["pattern", "glob"])
def test_a_zero_byte_in_the_search_is_refused_and_raises_nothing(
    work: Path, where: str
) -> None:
    given: JsonObject = {"pattern": "made-up", where: "made\0up"}
    result = asyncio.run(tools_on(work).call("search_files", given))
    assert isinstance(result, Failure), result
    assert (result.kind, result.effect) == ("invalid_input", "none")


def test_lines_around_a_match_come_in_groups_and_are_not_counted(work: Path) -> None:
    lines = ["a", "b needle", "c", "d", "e", "f", "g needle", "h needle", "7:i", "j"]
    (work / "a:b.txt").write_text("\n".join(lines) + "\n")
    assert search(work, pattern="needle", around=1) == said(
        "4 matching lines in 2 files.\n"
        "\n"
        "a:b.txt-1- a\n"
        "a:b.txt:2: b needle\n"
        "a:b.txt-3- c\n"
        "\n"
        "a:b.txt-6- f\n"
        "a:b.txt:7: g needle\n"
        "a:b.txt:8: h needle\n"
        "a:b.txt-9- 7:i\n"
        "\n"
        "sub/c.py:1: x = 'needle'"
    )


def test_folders_a_tool_made_are_skipped_unless_the_path_names_one(work: Path) -> None:
    for name in ("node_modules", ".venv", "__pycache__"):
        (work / name / "deep").mkdir(parents=True)
        (work / name / "deep" / "made.js").write_text("needle\n")
    left_out = "\n[Not searched: node_modules, .venv, __pycache__.]"
    found = search(work, pattern="needle").text
    assert found.startswith("3 matching lines in 2") and found.endswith(left_out)
    assert search(work, pattern="*.js", target="names") == said(
        f"No files match.{left_out}"
    )
    assert "Not searched" not in search(work, pattern="(").text
    inside = "node_modules/deep"
    assert search(work, pattern="needle", path=inside) == said(
        "1 matching lines in 1 files.\nnode_modules/deep/made.js:1: needle"
    )
    assert search(work, pattern="*.js", target="names", path="node_modules") == said(
        "1 files.\nnode_modules/deep/made.js"
    )


def test_names_to_leave_out_are_never_searched(work: Path) -> None:
    for name in (".env", "sub/.env", "..odd"):
        (work / name).write_text("needle in a hidden file\n")
    tools = tools_on(work, never_searched=HIDDEN_NAMES)
    for given, found in (
        ({"pattern": "needle"}, ["a:b.txt", "a:b.txt", "sub/c.py"]),
        ({"pattern": "needle", "path": "sub"}, ["sub/c.py"]),
        ({"pattern": "needle", "glob": "*"}, ["a:b.txt", "a:b.txt", "sub/c.py"]),
        ({"pattern": "needle", "glob": "*.py"}, ["sub/c.py"]),
        ({"pattern": "*", "target": "names"}, ["a:b.txt", "bin.dat", "sub/c.py"]),
    ):
        result = asyncio.run(tools.call("search_files", dict(given)))
        assert isinstance(result, ToolResult) and not result.is_error, result
        lines = [line for line in result.text.splitlines()[1:]]
        named = [line for line in lines if line.startswith(tuple(found))]
        assert len(named) == len(lines) == len(found), result.text
