"""A wake test run by the script check: its command, its input, and its exit read."""

import asyncio
import json
from pathlib import Path

import pytest

from lamplighter.ports import Command, ExecResult, Failure, WakeAnswer
from tests.script_check_kit import Folders, folders_in

SCRIPT = b'echo "made-up: two new notes"\n'
NAME = "made-up-wake"
DUE = "2026-11-30T07:40:00.000Z"


@pytest.fixture
def folders(tmp_path: Path) -> Folders:
    return folders_in(tmp_path)


def ended(
    exit_code: int | None,
    output: bytes = b"made-up: two new notes",
    signal: int | None = None,
    overflowed: bool = False,
    timed_out: bool = False,
) -> ExecResult:
    return ExecResult(exit_code, signal, output, overflowed, timed_out, False)


def woken(folders: Folders, ran: ExecResult | Failure) -> WakeAnswer:
    """Give the answer on a command the fake executor ends as `ran`."""
    ref = folders.put(NAME, SCRIPT)
    check = folders.check(lambda command: ran)
    return asyncio.run(check.wake(ref, "notes", DUE))


def test_exit_0_wakes_the_job_and_exit_1_finds_nothing_new(folders: Folders) -> None:
    assert woken(folders, ended(0)) == WakeAnswer("wake", "made-up: two new notes")
    said = ended(1, b"\n  made-up: nothing new\nsince 07:35\n")
    assert woken(folders, said) == WakeAnswer("nothing_new", "made-up: nothing new")


@pytest.mark.parametrize("code", [0, 1])
def test_an_exit_with_no_output_still_decides(folders: Folders, code: int) -> None:
    answer = woken(folders, ended(code, b" \n"))
    assert answer.result == ("wake" if code == 0 else "nothing_new")
    assert answer.evidence == f"The wake test exited {code}."


def test_any_other_end_is_unclear_and_says_how(folders: Folders) -> None:
    cases = [
        (ended(2), "The wake test ended with exit code 2."),
        (ended(None, signal=9), "The wake test ended by signal 9."),
        (
            ended(None, timed_out=True),
            "The wake test ended at its time limit of 30 seconds.",
        ),
        # A time limit is unclear whatever exit it was reported with.
        (
            ended(1, timed_out=True),
            "The wake test ended at its time limit of 30 seconds.",
        ),
        (ended(1, overflowed=True), "The wake test printed more than 1 MiB."),
    ]
    for ran, evidence in cases:
        assert woken(folders, ran) == WakeAnswer("unclear", evidence)


def test_an_executor_that_cannot_start_it_is_unclear(folders: Folders) -> None:
    refused = Failure(
        kind="unavailable", effect="none", message="Made up.", source="made-up"
    )
    answer = woken(folders, refused)
    assert answer == WakeAnswer("unclear", "The wake test could not run: Made up.")


def test_its_evidence_is_one_line_of_at_most_300_characters(
    folders: Folders,
) -> None:
    answer = woken(folders, ended(0, b"made\tup " + b"x" * 400 + b"\nnext"))
    assert answer.evidence.startswith("made up xxx")
    assert answer.evidence.endswith("x (cut)")
    assert len(answer.evidence) == 300


def test_it_runs_behind_the_check_wall_with_half_its_time_and_its_occurrence(
    folders: Folders,
) -> None:
    ref = folders.put(NAME, SCRIPT)
    seen: list[Command] = []

    def answer(command: Command) -> ExecResult:
        seen.append(command)
        assert Path(command.env["HOME"]).is_dir()
        return ended(0)

    asyncio.run(folders.check(answer).wake(ref, "notes", DUE))
    (command,) = seen
    ((_, _, scratch),) = folders.walls
    assert command.profile == "check"
    assert command.cwd == str(folders.work)
    assert command.argv[:4] == ("/bin/bash", "-c", SCRIPT.decode(), "wake")
    assert json.loads(command.argv[4]) == {"v": 1, "job_id": "notes", "due_at": DUE}
    assert command.argv[4] == '{"due_at":"' + DUE + '","job_id":"notes","v":1}'
    assert (command.wall_ms, command.capture_bytes) == (30_000, 1_048_576)
    assert command.env["HOME"] == f"{scratch}/home"
    assert not Path(scratch).exists()


def test_a_real_script_s_exit_decides(folders: Folders) -> None:
    check = folders.check()
    for script, result in ((b"exit 0\n", "wake"), (b"exit 1\n", "nothing_new")):
        ref = folders.put(NAME, script)
        assert asyncio.run(check.wake(ref, "notes", DUE)).result == result
    assert list(folders.scratch.iterdir()) == []


def test_a_cancel_is_let_through_once_the_command_has_ended(
    folders: Folders,
) -> None:
    ref = folders.put(NAME, b"sleep 30\n")
    check = folders.check()

    async def scene() -> None:
        call = asyncio.ensure_future(check.wake(ref, "notes", DUE))
        await asyncio.sleep(0.5)
        call.cancel()
        await call

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(scene())
    assert list(folders.scratch.iterdir()) == []
