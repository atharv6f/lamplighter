"""Runs a check script behind the check wall, and reads its exit as a verdict.

A wake test runs the same way, and its exit is read as whether to run.
"""

import asyncio
import os
import stat
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

from lamplighter.adapters.script_check.folders import remove_folder
from lamplighter.adapters.script_check.input import check_input, wake_input
from lamplighter.adapters.script_check.labels import labels_of
from lamplighter.adapters.script_check.measured import (
    measured_of,
    measured_path,
    strength_of,
)
from lamplighter.adapters.script_check.script import read_script
from lamplighter.ports import (
    MOST_EVIDENCE_CHARS,
    MOST_WAKE_EVIDENCE_CHARS,
    PYTHON_LINE,
    CheckOutcome,
    CheckRef,
    CheckVerdict,
    Command,
    Evidence,
    ExecResult,
    Executor,
    Failure,
    IdSource,
    JobResult,
    Measured,
    Strength,
    WakeAnswer,
    WakeResult,
    is_check_name,
    is_hash,
    verdict_problems,
)

BASH = "/bin/bash"
_RUN_PYTHON = Path(__file__).with_name("run_python.py").read_text(encoding="utf-8")
CHECK_WALL_MS = 60_000
# A wake test runs before every time of its job, so it gets half as long.
WAKE_WALL_MS = 30_000
CAPTURE_BYTES = 1_048_576
_CUT_MARK = " (cut)"
_SOURCE = "Check/script"
# The notes of a check whose script ran and gave no answer. Every other
# note this file writes says that no byte of the claimed script ran.
_NO_EVIDENCE = "The check gave no evidence."
_OVERFLOW = "The check printed more than 1 MiB."
_ENDED = "The check ended "
# What a verdict says when no bytes of the claimed hash ran.
_UNMEASURED: tuple[Strength, Measured] = ("necessary_only", "none")

# Gives the executor and the environment of a check's command, for a work
# folder and a check's own new scratch folder. Only `app/main.py` writes
# one, so only it builds the executor's adapter.
type CheckWall = Callable[[str, str], tuple[Executor, Mapping[str, str]]]


class ScriptCheck:
    """Runs `<checks>/<name>.sh` under the `check` wall. Satisfies Check.

    A script whose first line is `PYTHON_LINE` is run by the Python that runs
    this app, and any other by bash. So its bytes alone say how it is read.
    The script is never run from the store, which the wall closes: its
    bytes are read here, hashed, and passed on as the command's text,
    so the hash on the verdict is the hash of what ran. Each run gets a new,
    empty scratch folder of its own, with its own home and temp folders,
    removed after it, so nothing a run wrote is read as a program's
    settings.
    """

    def __init__(
        self,
        checks_dir: str,
        work_dir: str,
        scratch_root: str,
        wall: CheckWall,
        ids: IdSource,
    ) -> None:
        """Run the checks of `checks_dir` in `work_dir`, each in a new folder."""
        self._checks = Path(checks_dir)
        self._work = work_dir
        self._scratch_root = Path(scratch_root)
        self._wall = wall
        self._ids = ids

    async def run(self, ref: CheckRef, result: JobResult) -> CheckVerdict:
        """Run the check named by `ref` on `result`, and give its verdict.

        Raises ValueError for a ref that names no check or no hash, as the
        port says.
        """
        if not is_check_name(ref.name) or not is_hash(ref.hash):
            raise ValueError(f"a check ref names no check: {ref}")
        script = self._script(ref)
        if isinstance(script, Evidence):
            return _verdict(ref, "unknown", (script,), _UNMEASURED, tainted=False)
        labels = labels_of(script)
        argv = _command(script, "check", check_input(result, labels.reads_reply))
        ran = await self._run_in_new_folder(argv, CHECK_WALL_MS)
        if isinstance(ran, Failure):
            # No word of the script is read, so the verdict rests on nothing
            # it said, and on no count of its planted cases.
            note = _note(f"The check could not run: {ran.message.rstrip('.')}.")
            return _verdict(ref, "unknown", (note,), _UNMEASURED, tainted=False)
        # Read after the run, so a plant that writes the file meanwhile
        # gives at worst the counts from before it.
        measured = measured_of(measured_path(self._checks, ref.name), ref.hash)
        strength = (strength_of(labels.strength, measured), measured)
        outcome, evidence = _answer(ran)
        return _verdict(ref, outcome, evidence, strength, labels.reads_reply)

    async def wake(self, ref: CheckRef, job_id: str, due_at: str) -> WakeAnswer:
        """Run the wake test named by `ref`: exit 0 wakes the job, exit 1 does not.

        Anything else is `unclear`, which the job runs on, as one with no
        test would. Raises ValueError for a ref that names no check or no
        hash, as the port says.
        """
        if not is_check_name(ref.name) or not is_hash(ref.hash):
            raise ValueError(f"a check ref names no check: {ref}")
        script = self._script(ref)
        if isinstance(script, Evidence):
            return _wake_answer("unclear", script.text)
        argv = _command(script, "wake", wake_input(job_id, due_at))
        ran = await self._run_in_new_folder(argv, WAKE_WALL_MS)
        if isinstance(ran, Failure):
            why = ran.message.rstrip(".")
            return _wake_answer("unclear", f"The wake test could not run: {why}.")
        return _woken(ran)

    def _script(self, ref: CheckRef) -> str | Evidence:
        """Give the script's text, or why it is not run, as a note."""
        script = read_script(self._checks, ref.name)
        if isinstance(script, str):
            return _note(script)
        if script.hash != ref.hash:
            return _note("The check changed after this occurrence was claimed.")
        return script.text

    async def _run_in_new_folder(
        self, argv: tuple[str, ...], wall_ms: int
    ) -> ExecResult | Failure:
        folder = self._scratch_root / self._ids.new_id()
        try:
            folder.mkdir(mode=stat.S_IRWXU, parents=True)
        except OSError as error:
            return _unmade(error)
        try:
            for inner in ("home", "tmp"):
                (folder / inner).mkdir(mode=stat.S_IRWXU)
        except OSError as error:
            remove_folder(folder, "A check's scratch folder")
            return _unmade(error)
        executor, env = self._wall(self._work, str(folder))
        command = Command(
            argv=argv,
            cwd=self._work,
            env=env,
            profile="check",
            wall_ms=wall_ms,
            capture_bytes=CAPTURE_BYTES,
        )
        try:
            ran = await executor.run(command)
        finally:
            remove_folder(folder, "A check's scratch folder")
        # The executor gives a result when it is cancelled, so the cancel of
        # this task is let through here, once the command has ended.
        task = asyncio.current_task()
        if task is not None and task.cancelling():
            raise asyncio.CancelledError
        return ran


def _command(script: str, name: str, given: str) -> tuple[str, ...]:
    """Give the command that runs the script on its one argument, `given`."""
    if script.partition("\n")[0] != PYTHON_LINE:
        return (BASH, "-c", script, name, given)
    # The program itself and not a virtual environment's link to it, since the
    # wall opens the folder it is installed in and no other. `-I` keeps out
    # whatever module the run left in the work folder.
    python = os.path.realpath(sys.executable)
    return (python, "-I", "-c", _RUN_PYTHON, script, given)


def script_ran(verdict: CheckVerdict) -> bool:
    """Say whether a script check's verdict comes from its script having run.

    It did not when the script was missing, unreadable, other bytes than
    claimed, or when the wall or its scratch folder could not be made: the
    verdict is then unknown with a note that says why.
    """
    first = verdict.evidence[0]
    if first.kind != "note":
        return True
    return first.text in (_NO_EVIDENCE, _OVERFLOW) or first.text.startswith(_ENDED)


def _answer(ran: ExecResult) -> tuple[CheckOutcome, tuple[Evidence, ...]]:
    output = _output(ran)
    if ran.overflowed:
        return "unknown", (_note(_OVERFLOW),)
    if ran.exit_code in (0, 1):
        if output is None:
            return "unknown", (_note(_NO_EVIDENCE),)
        return ("pass" if ran.exit_code == 0 else "fail"), (output,)
    ended = _note(f"{_ENDED}{_how(ran, CHECK_WALL_MS)}.")
    return "unknown", (ended,) if output is None else (ended, output)


def _woken(ran: ExecResult) -> WakeAnswer:
    # Output more than the cap was cut off, so the exit is not the script's
    # own answer.
    if ran.overflowed:
        return _wake_answer("unclear", "The wake test printed more than 1 MiB.")
    if ran.exit_code in (0, 1) and not ran.timed_out and ran.signal is None:
        result: WakeResult = "wake" if ran.exit_code == 0 else "nothing_new"
        line = _first_line(ran)
        return _wake_answer(result, line or f"The wake test exited {ran.exit_code}.")
    return _wake_answer("unclear", f"The wake test ended {_how(ran, WAKE_WALL_MS)}.")


def _first_line(ran: ExecResult) -> str:
    text = ran.output.decode("utf-8", errors="replace")
    return next((line.strip() for line in text.splitlines() if line.strip()), "")


def _wake_answer(result: WakeResult, text: str) -> WakeAnswer:
    # One line for the log, so a script's output cannot add lines of its own.
    line = " ".join(text.split())
    if len(line) > MOST_WAKE_EVIDENCE_CHARS:
        line = line[: MOST_WAKE_EVIDENCE_CHARS - len(_CUT_MARK)] + _CUT_MARK
    return WakeAnswer(result, line)


def _how(ran: ExecResult, wall_ms: int) -> str:
    if ran.timed_out:
        return f"at its time limit of {wall_ms // 1000} seconds"
    if ran.signal is not None:
        return f"by signal {ran.signal}"
    return f"with exit code {ran.exit_code}"


def _output(ran: ExecResult) -> Evidence | None:
    text = ran.output.decode("utf-8", errors="replace").strip()
    if not text:
        return None
    return Evidence("output", _cut(text))


def _note(text: str) -> Evidence:
    # A note can hold a path or a system's message, so it is cut as output is.
    return Evidence("note", _cut(text))


def _cut(text: str) -> str:
    if len(text) <= MOST_EVIDENCE_CHARS:
        return text
    return text[: MOST_EVIDENCE_CHARS - len(_CUT_MARK)] + _CUT_MARK


def _verdict(
    ref: CheckRef,
    outcome: CheckOutcome,
    evidence: tuple[Evidence, ...],
    strength: tuple[Strength, Measured],
    tainted: bool,
) -> CheckVerdict:
    verdict = CheckVerdict(
        outcome=outcome,
        strength=strength[0],
        measured=strength[1],
        evidence=evidence,
        check_id=ref.name,
        check_hash=ref.hash,
        tainted=tainted,
    )
    problems = verdict_problems(verdict)
    if problems:
        raise ValueError(f"the script check made a verdict that breaks: {problems}")
    return verdict


def _unmade(error: OSError) -> Failure:
    return Failure(
        kind="unavailable",
        effect="none",
        message=f"Its scratch folder could not be made: {error.strerror}.",
        source=_SOURCE,
    )
