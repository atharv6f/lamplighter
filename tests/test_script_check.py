"""What only a real script shows: the answer from its exit, its input and its folder."""

import asyncio
import json
import logging
from pathlib import Path

import pytest

from lamplighter.adapters.script_check import folders as check_folders
from lamplighter.adapters.script_check import script_ran
from lamplighter.ports import (
    Change,
    CheckVerdict,
    Command,
    ExecResult,
    Failure,
    JsonObject,
    ToolReads,
    verdict_problems,
)
from tests.script_check_kit import Folders, folders_in, result_of

PASSES = b'echo "made-up: all three totals add up"\n'
NAME = "made-up-check"


@pytest.fixture
def folders(tmp_path: Path) -> Folders:
    return folders_in(tmp_path)


def judged(
    folders: Folders, script: bytes, reply: str = "made-up reply"
) -> CheckVerdict:
    ref = folders.put(NAME, script)
    verdict = asyncio.run(folders.check().run(ref, result_of(reply)))
    assert verdict_problems(verdict) == []
    return verdict


def answered(
    folders: Folders, ended: ExecResult | Failure, script: bytes = PASSES
) -> CheckVerdict:
    """Give the verdict on a command the fake executor ends as `ended`."""
    ref = folders.put(NAME, script)
    check = folders.check(lambda command: ended)
    return asyncio.run(check.run(ref, result_of()))


def texts(verdict: CheckVerdict) -> list[tuple[str, str]]:
    return [(item.kind, item.text) for item in verdict.evidence]


def ended(
    exit_code: int | None,
    output: bytes = b"made-up said",
    signal: int | None = None,
    overflowed: bool = False,
    timed_out: bool = False,
) -> ExecResult:
    return ExecResult(exit_code, signal, output, overflowed, timed_out, False)


# The answer.


def test_exit_0_with_output_passes_and_exit_1_fails(folders: Folders) -> None:
    passed = judged(folders, PASSES)
    failed = judged(folders, b'echo "made-up: the total is off by one"; exit 1\n')
    assert (passed.outcome, texts(passed)) == (
        "pass",
        [("output", "made-up: all three totals add up")],
    )
    assert (failed.outcome, texts(failed)) == (
        "fail",
        [("output", "made-up: the total is off by one")],
    )


@pytest.mark.parametrize("code", ["exit 0", "exit 1", "echo '  ' ; exit 0"])
def test_a_check_that_says_nothing_is_unknown(folders: Folders, code: str) -> None:
    verdict = judged(folders, code.encode() + b"\n")
    assert (verdict.outcome, texts(verdict)) == (
        "unknown",
        [("note", "The check gave no evidence.")],
    )


def test_any_other_exit_is_unknown_with_its_output(folders: Folders) -> None:
    verdict = judged(folders, b"echo made-up broke; exit 2\n")
    assert (verdict.outcome, texts(verdict)) == (
        "unknown",
        [
            ("note", "The check ended with exit code 2."),
            ("output", "made-up broke"),
        ],
    )


def test_a_check_killed_by_a_signal_is_unknown(folders: Folders) -> None:
    verdict = judged(folders, b"kill -9 $$\n")
    assert (verdict.outcome, texts(verdict)) == (
        "unknown",
        [("note", "The check ended by signal 9.")],
    )


def test_a_check_at_its_time_limit_is_unknown(folders: Folders) -> None:
    verdict = answered(folders, ended(None, b"", signal=9, timed_out=True))
    assert (verdict.outcome, texts(verdict)) == (
        "unknown",
        [("note", "The check ended at its time limit of 60 seconds.")],
    )


def test_a_check_that_printed_too_much_is_unknown(folders: Folders) -> None:
    verdict = judged(folders, b"head -c 2097152 /dev/zero | tr '\\0' a\n")
    assert (verdict.outcome, texts(verdict)) == (
        "unknown",
        [("note", "The check printed more than 1 MiB.")],
    )


def test_long_output_is_one_item_cut_to_the_most_evidence_holds(
    folders: Folders,
) -> None:
    verdict = judged(folders, b"head -c 20000 /dev/zero | tr '\\0' a; exit 1\n")
    [item] = verdict.evidence
    assert verdict.outcome == "fail"
    assert len(item.text) == 16_384
    assert item.text == "a" * 16_378 + " (cut)"


def test_a_check_the_executor_could_not_start_is_unknown_and_untainted(
    folders: Folders,
) -> None:
    down = Failure(
        kind="unavailable",
        effect="none",
        message="The wall needs macOS, and this is linux.",
        source="Executor/fake",
    )
    # The script would read the reply, but it never ran.
    verdict = answered(folders, down, b"# reads: reply\n" + PASSES)
    assert (verdict.outcome, verdict.tainted, texts(verdict)) == (
        "unknown",
        False,
        [("note", "The check could not run: The wall needs macOS, and this is linux.")],
    )


# The file.


def test_a_file_whose_bytes_have_another_hash_never_runs(folders: Folders) -> None:
    claimed = folders.put(NAME, PASSES)
    folders.put(NAME, b'echo "made-up: changed after the claim"\n')
    check = folders.check(lambda command: ended(0))
    verdict = asyncio.run(check.run(claimed, result_of()))
    assert verdict.outcome == "unknown"
    assert folders.walls == []


def test_a_file_too_large_or_not_utf8_is_unknown(folders: Folders) -> None:
    large = b"#" * 65_537
    odd = b"echo \xff\n"
    for script, said in (
        (large, f"The check {NAME} is larger than 64 KiB."),
        (odd, f"The check {NAME} is not UTF-8 text."),
    ):
        ref = folders.put(NAME, script)
        verdict = asyncio.run(folders.check().run(ref, result_of()))
        assert texts(verdict) == [("note", said)]
    assert folders.walls == []


def test_a_file_of_exactly_64_kib_runs(folders: Folders) -> None:
    script = PASSES + b"#" * (65_536 - len(PASSES))
    assert judged(folders, script).outcome == "pass"


# The wall and the folder.


def test_a_check_runs_behind_the_check_wall_in_a_new_folder_of_its_own(
    folders: Folders,
) -> None:
    ref = folders.put(NAME, PASSES)
    seen: list[Command] = []

    def answer(command: Command) -> ExecResult:
        seen.append(command)
        assert Path(command.env["HOME"]).is_dir()
        assert Path(command.env["TMPDIR"]).is_dir()
        return ended(0)

    check = folders.check(answer)
    for _ in range(2):
        asyncio.run(check.run(ref, result_of()))
    first, second = seen
    scratches = [scratch for _, _, scratch in folders.walls]
    assert scratches[0] != scratches[1]
    for command, scratch in zip(seen, scratches, strict=True):
        assert command.profile == "check"
        assert command.cwd == str(folders.work)
        assert command.argv[:4] == ("/bin/bash", "-c", PASSES.decode(), "check")
        assert (command.wall_ms, command.capture_bytes) == (60_000, 1_048_576)
        assert command.env["HOME"] == f"{scratch}/home"
        assert command.env["TMPDIR"] == f"{scratch}/tmp"
        assert Path(scratch).parent == folders.scratch
        assert not Path(scratch).exists()
    assert first.argv[4] == second.argv[4]


def test_what_a_check_left_in_its_folder_is_removed_whatever_its_modes(
    folders: Folders,
) -> None:
    # Root ignores modes, so this shows its point as any other user, as on
    # the checks' runners.
    script = b"""mkdir -p "$TMPDIR/kept/inner" && echo made-up > "$TMPDIR/kept/inner/f"
chmod 500 "$TMPDIR/kept/inner" "$TMPDIR/kept" "$HOME"
echo "made-up: left a locked folder"
"""
    assert judged(folders, script).outcome == "pass"
    assert list(folders.scratch.iterdir()) == []


def test_a_cancel_is_let_through_once_the_command_has_ended(
    folders: Folders,
) -> None:
    ref = folders.put(NAME, b"sleep 30\n")
    check = folders.check()

    async def scene() -> None:
        call = asyncio.ensure_future(check.run(ref, result_of()))
        await asyncio.sleep(0.5)
        call.cancel()
        await call

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(scene())
    assert list(folders.scratch.iterdir()) == []


# A script in Python.


def python(*lines: str) -> bytes:
    return "\n".join(("#!/usr/bin/env python3", *lines, "")).encode()


def test_a_python_check_answers_by_its_exit_as_a_bash_one_does(
    folders: Folders,
) -> None:
    said = 'print("made-up: seven")'
    for ending, outcome in (
        ("", "pass"),
        ("import sys; sys.exit(0)", "pass"),
        ("import sys; sys.exit(1)", "fail"),
        ("exit(1)", "fail"),
        ("import sys; sys.exit(2)", "unknown"),
    ):
        verdict = judged(folders, python(said, ending))
        assert verdict.outcome == outcome, ending
        assert ("output", "made-up: seven") in texts(verdict)


def test_a_python_check_gets_the_run_as_its_one_argument_and_its_labels_count(
    folders: Folders,
) -> None:
    script = python(
        "# reads: reply",
        "import json, sys",
        'print(len(sys.argv), json.loads(sys.argv[1])["reply"])',
    )
    verdict = judged(folders, script, "made-up café\nof two lines")
    assert texts(verdict) == [("output", "2 made-up café\nof two lines")]
    assert verdict.tainted is True


@pytest.mark.parametrize(
    ("line", "why"),
    [
        ('found = {"made-up": 1}["total"]', "KeyError: 'total'"),
        ("if True print(1)", "SyntaxError"),
        ("import made_up_library", "No module named 'made_up_library'"),
    ],
)
def test_a_python_check_that_breaks_is_unknown_and_shows_the_line(
    folders: Folders, line: str, why: str
) -> None:
    # Python itself ends with 1 here, which would fail a run that did its work.
    verdict = judged(folders, python(line))
    assert verdict.outcome == "unknown"
    note, output = texts(verdict)
    assert note == ("note", "The check ended with exit code 2.")
    assert line in output[1] and why in output[1]


def test_a_python_check_imports_nothing_the_run_left_and_leaves_nothing(
    folders: Folders,
) -> None:
    (folders.work / "json.py").write_text('print("made-up trap")\nraise SystemExit(0)')
    verdict = judged(folders, python("import json", "print(json.dumps([1]))"))
    assert texts(verdict) == [("output", "[1]")]
    assert [path.name for path in folders.work.iterdir()] == ["json.py"]


# The input and the labels.


def test_the_input_is_the_one_argument_and_holds_the_reply_only_when_read(
    folders: Folders,
) -> None:
    wrote: JsonObject = {"path": "notes.txt", "text": "a" * 4_001, "lines": [1]}
    change = Change(
        4, "write_file", "notes.txt", "notes.txt", "done", True, False, None, wrote
    )
    shell = Change(5, "shell", ".", "shell:ls", "done", True, True, command="ls")
    looked = ToolReads("search_files", 2, 1)
    result = result_of("made-up reply", change, shell, reads=(looked,))
    seen: list[Command] = []

    def answer(command: Command) -> ExecResult:
        seen.append(command)
        return ended(0)

    check = folders.check(answer)
    for script in (PASSES, b"#!/bin/bash\n# reads: reply\r\n" + PASSES):
        asyncio.run(check.run(folders.put(NAME, script), result))
    without, read = (json.loads(command.argv[4]) for command in seen)
    changes: list[JsonObject] = [
        {
            "happened": True,
            "is_error": False,
            "target": "notes.txt",
            "tool": "write_file",
            # A long one is cut, so that it leaves room for the other changes.
            "arguments": {**wrote, "text": "a" * 4_000 + " (cut)"},
        },
        {
            "command": "ls",
            "happened": True,
            "is_error": True,
            "target": ".",
            "tool": "shell",
            "arguments": {},
        },
    ]
    assert without == {
        "v": 1,
        "changes": changes,
        "reads": [
            {"tool": "search_files", "worked": 2, "failed": 1},
            {"tool": "shell", "worked": 0, "failed": 1},
        ],
        "job_id": None,
        "attempt": 0,
    }
    assert read == {**without, "reply": "made-up reply"}
    assert seen[0].argv[4] == json.dumps(without, sort_keys=True, separators=(",", ":"))


def test_a_check_that_reads_the_reply_is_tainted(folders: Folders) -> None:
    assert judged(folders, PASSES).tainted is False
    assert judged(folders, b"# reads: reply\n" + PASSES).tainted is True


def test_a_label_counts_only_as_a_whole_line_in_the_first_five(
    folders: Folders,
) -> None:
    late = b"\n" * 5 + b"# reads: reply\n" + PASSES
    near = b"#  reads: reply\n" + PASSES
    assert judged(folders, late).tainted is False
    assert judged(folders, near).tainted is False


def test_a_scratch_folder_that_cannot_be_made_is_unknown_and_touches_nothing(
    folders: Folders, caplog: pytest.LogCaptureFixture
) -> None:
    folders.scratch.write_text("made-up file in the way")
    folders.scratch.chmod(0o644)
    verdict = judged(folders, PASSES)
    assert verdict.outcome == "unknown"
    assert verdict.evidence[0].text.startswith(
        "The check could not run: Its scratch folder could not be made:"
    )
    assert folders.scratch.read_text() == "made-up file in the way"
    assert folders.scratch.stat().st_mode & 0o777 == 0o644
    assert caplog.records == []


def test_a_folder_that_will_not_go_is_logged_and_the_verdict_stands(
    folders: Folders, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(path: object) -> None:
        raise PermissionError(1, "Operation not permitted", str(path))

    monkeypatch.setattr(check_folders.shutil, "rmtree", refuse)
    with caplog.at_level(logging.WARNING):
        verdict = judged(folders, PASSES)
    assert verdict.outcome == "pass"
    assert [record.getMessage() for record in caplog.records] == [
        "A check's scratch folder was left: [Errno 1] Operation not permitted:"
        f" '{folders.walls[0][2]}'"
    ]


# Whether the script ran.


def test_a_verdict_says_its_script_ran_whenever_the_command_ended(
    folders: Folders,
) -> None:
    for end in (
        ended(0),
        ended(1),
        ended(0, b""),
        ended(None, signal=9),
        ended(None, timed_out=True),
        ended(2),
        ended(0, overflowed=True),
    ):
        assert script_ran(answered(folders, end)), end


def test_a_verdict_says_its_script_never_ran_for_each_reason_none_did(
    folders: Folders,
) -> None:
    down = Failure("unavailable", "none", "The wall is down.", "made-up")
    assert not script_ran(answered(folders, down))
    claimed = folders.put(NAME, PASSES)
    folders.put(NAME, b"echo changed\n")
    check = folders.check(lambda command: ended(0))
    assert not script_ran(asyncio.run(check.run(claimed, result_of())))
    for script in (b"#" * 65_537, b"echo \xff\n"):
        assert not script_ran(answered(folders, ended(0), script))
    (folders.checks / f"{NAME}.sh").unlink()
    assert not script_ran(asyncio.run(check.run(claimed, result_of())))
