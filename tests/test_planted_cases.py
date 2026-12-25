"""Reading a check's planted cases: what each holds, and each way one is refused."""

import json
import os
from pathlib import Path

import pytest

from lamplighter.app.planted_cases import PLANTED, read_cases
from lamplighter.ports import Change, JobResult, ToolReads
from tests.planted_kit import put_case

SHELL_CHANGE = {
    "tool": "shell",
    "target": ".",
    "command": "make total",
    "happened": True,
    "is_error": False,
}


def one_case(tmp_path: Path, changes: object = None) -> Path:
    folder = tmp_path / "made-up.planted"
    put_case(folder / "a-case", "wrong", "7", reply="made-up reply")
    if changes is not None:
        (folder / "a-case" / "changes.json").write_text(json.dumps(changes))
    return folder


def test_cases_are_read_in_name_order_with_their_runs(tmp_path: Path) -> None:
    folder = tmp_path / "made-up.planted"
    put_case(folder / "b-right", "right", "6")
    put_case(folder / "a-wrong", "wrong", None, reply="")
    cases = read_cases(folder)
    assert not isinstance(cases, str)
    assert [(case.name, case.expect) for case in cases] == [
        ("a-wrong", "wrong"),
        ("b-right", "right"),
    ]
    assert cases[0].result == JobResult(PLANTED, PLANTED, "", (), (), None, 0)
    assert cases[1].work == folder / "b-right" / "work"


def test_a_folder_that_is_not_there_has_no_cases(tmp_path: Path) -> None:
    assert read_cases(tmp_path / "made-up.planted") == ()


def test_changes_become_the_run_s_changes_by_their_place(tmp_path: Path) -> None:
    write = {
        "tool": "write_file",
        "target": "total.txt",
        "happened": None,
        "is_error": True,
    }
    asked = {"path": "total.txt"}
    failed = {**write, "happened": False, "is_error": False, "arguments": asked}
    cases = read_cases(one_case(tmp_path, [SHELL_CHANGE, write, failed]))
    assert not isinstance(cases, str)
    assert cases[0].result.changes == (
        Change(1, "shell", ".", "shell:make total", "done", True, False, "make total"),
        Change(2, "write_file", "total.txt", "total.txt", "unknown", None, True),
        Change(
            3,
            "write_file",
            "total.txt",
            "total.txt",
            "failed",
            False,
            False,
            arguments=asked,
        ),
    )


@pytest.mark.parametrize(
    "change",
    [
        {k: v for k, v in SHELL_CHANGE.items() if k != "command"},
        {**SHELL_CHANGE, "tool": "write_file"},
        {**SHELL_CHANGE, "happened": 1},
        {**SHELL_CHANGE, "is_error": 0},
        {**SHELL_CHANGE, "target": 7},
        {**SHELL_CHANGE, "command": None},
        {**SHELL_CHANGE, "state": "done"},
        {**SHELL_CHANGE, "arguments": "make total"},
        "shell",
    ],
)
def test_a_change_not_of_the_one_shape_is_refused(
    tmp_path: Path, change: object
) -> None:
    folder = one_case(tmp_path, [SHELL_CHANGE, change])
    assert read_cases(folder) == (
        f"Change 2 of {folder / 'a-case' / 'changes.json'} must have exactly"
        " tool, target, happened and is_error, command for shell, and arguments if"
        " you like."
    )


def test_changes_that_are_not_a_list_or_not_json_are_refused(tmp_path: Path) -> None:
    folder = one_case(tmp_path, {"changes": []})
    changes = folder / "a-case" / "changes.json"
    assert read_cases(folder) == f"{changes} must hold a list of changes."
    changes.write_text("[")
    assert read_cases(folder) == f"{changes} is not JSON."


def test_reads_become_the_run_s_reads(tmp_path: Path) -> None:
    folder = one_case(tmp_path)
    reads = folder / "a-case" / "reads.json"
    reads.write_text('[{"tool": "mail__find", "worked": 2, "failed": 1}]')
    cases = read_cases(folder)
    assert not isinstance(cases, str), cases
    assert cases[0].result.reads == (ToolReads("mail__find", 2, 1),)
    reads.write_text("{}")
    assert read_cases(folder) == f"{reads} must hold a list of reads."


@pytest.mark.parametrize(
    "entry",
    [
        {"tool": "mail__find", "worked": 1},
        {"tool": "mail__find", "worked": True, "failed": 0},
        {"tool": "mail__find", "worked": -1, "failed": 0},
        {"tool": "mail__find", "worked": 1, "failed": 0, "target": "x"},
        {"tool": 7, "worked": 1, "failed": 0},
        "mail__find",
    ],
)
def test_a_read_not_of_the_one_shape_is_refused(tmp_path: Path, entry: object) -> None:
    folder = one_case(tmp_path)
    reads = folder / "a-case" / "reads.json"
    reads.write_text(json.dumps([entry]))
    assert read_cases(folder) == (
        f"Entry 1 of {reads} must have exactly tool, worked and failed, with"
        " whole counts from 0."
    )


@pytest.mark.parametrize("text", ["wrong", "Wrong\n", "right\n\n", ""])
def test_an_expect_that_is_not_wrong_or_right_is_refused(
    tmp_path: Path, text: str
) -> None:
    folder = one_case(tmp_path)
    (folder / "a-case" / "expect").write_text(text)
    assert read_cases(folder) == (
        f"{folder / 'a-case' / 'expect'} must hold wrong or right, and a newline."
    )


@pytest.mark.parametrize("missing", ["expect", "reply.txt", "work"])
def test_a_case_without_one_of_its_parts_is_refused(
    tmp_path: Path, missing: str
) -> None:
    folder = one_case(tmp_path)
    part = folder / "a-case" / missing
    if part.is_dir():
        os.rename(part, folder / "a-case" / "elsewhere")
    else:
        part.unlink()
    assert read_cases(folder) == f"{part} could not be read: No such file or directory."


@pytest.mark.parametrize("linked", ["", "work", "expect", "reply.txt", "changes.json"])
def test_a_link_in_place_of_a_part_is_refused(tmp_path: Path, linked: str) -> None:
    folder = one_case(tmp_path, [SHELL_CHANGE])
    part = folder / "a-case" / linked if linked else folder / "a-case"
    os.rename(part, tmp_path / "moved")
    part.symlink_to(tmp_path / "moved")
    kind = "folder" if linked in ("", "work") else "file"
    assert read_cases(folder) == f"{part} must be a {kind}."


def test_a_case_with_a_name_out_of_the_rule_is_refused(tmp_path: Path) -> None:
    folder = tmp_path / "made-up.planted"
    put_case(folder / "Made\x1bUp", "wrong", "7")
    assert read_cases(folder) == (
        f"{folder}/Made\\x1bUp is not named as a case is: 1 to 40 of a-z, 0-9 and -."
    )


def test_a_reply_that_is_not_utf8_is_refused(tmp_path: Path) -> None:
    folder = one_case(tmp_path)
    reply = folder / "a-case" / "reply.txt"
    reply.write_bytes(b"\xff")
    assert read_cases(folder) == f"{reply} is not UTF-8 text."


def test_a_reply_keeps_its_carriage_returns(tmp_path: Path) -> None:
    folder = one_case(tmp_path)
    (folder / "a-case" / "reply.txt").write_bytes(b"made-up\r\nreply\r")
    cases = read_cases(folder)
    assert not isinstance(cases, str)
    assert cases[0].result.reply == "made-up\r\nreply\r"
    (folder / "a-case" / "expect").write_bytes(b"wrong\r\n")
    assert read_cases(folder) == (
        f"{folder / 'a-case' / 'expect'} must hold wrong or right, and a newline."
    )


def test_an_entry_whose_name_starts_with_a_dot_is_left_out(tmp_path: Path) -> None:
    folder = one_case(tmp_path)
    (folder / ".DS_Store").write_bytes(b"made-up")
    put_case(folder / ".hidden", "wrong", "7")
    cases = read_cases(folder)
    assert not isinstance(cases, str)
    assert [case.name for case in cases] == ["a-case"]


def test_changes_nested_past_the_stack_are_refused(tmp_path: Path) -> None:
    folder = one_case(tmp_path)
    changes = folder / "a-case" / "changes.json"
    changes.write_text("[" * 100_000 + "]" * 100_000)
    assert read_cases(folder) == f"{changes} is not JSON."
