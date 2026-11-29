"""Runs a check script behind the check wall, and reads its exit as a verdict."""

import asyncio
import hashlib
import logging
import os
import shutil
import stat
from collections.abc import Callable, Mapping
from pathlib import Path

from lamplighter.adapters.script_check.input import check_input
from lamplighter.adapters.script_check.labels import labels_of
from lamplighter.adapters.script_check.measured import (
    measured_of,
    measured_path,
    strength_of,
)
from lamplighter.ports import (
    MOST_EVIDENCE_CHARS,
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
    is_check_name,
    is_hash,
    verdict_problems,
)

_log = logging.getLogger(__name__)

BASH = "/bin/bash"
MOST_SCRIPT_BYTES = 65_536
CHECK_WALL_MS = 60_000
CAPTURE_BYTES = 1_048_576
_CUT_MARK = " (cut)"
_SOURCE = "Check/script"
# What a verdict says when no bytes of the claimed hash ran.
_UNMEASURED: tuple[Strength, Measured] = ("necessary_only", "none")

# Gives the executor and the environment of a check's command, for a work
# folder and a check's own new scratch folder. Only `app/main.py` writes
# one, so only it builds the executor's adapter.
type CheckWall = Callable[[str, str], tuple[Executor, Mapping[str, str]]]


class ScriptCheck:
    """Runs `<checks>/<name>.sh` with bash, under the `check` wall. Satisfies Check.

    The script is never run from the store, which the wall closes: its
    bytes are read here, hashed, and passed to bash as the command's text,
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
        argv = (BASH, "-c", script, "check", check_input(result, labels.reads_reply))
        ran = await self._run_in_new_folder(argv)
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

    def _script(self, ref: CheckRef) -> str | Evidence:
        """Give the script's text, or why it is not run, as a note."""
        path = self._checks / f"{ref.name}.sh"
        try:
            with path.open("rb") as file:
                data = file.read(MOST_SCRIPT_BYTES + 1)
        except (FileNotFoundError, NotADirectoryError):
            return _note(f"The check {ref.name} is not there.")
        except OSError as error:
            return _note(f"The check {ref.name} could not be read: {error.strerror}.")
        if len(data) > MOST_SCRIPT_BYTES:
            return _note(f"The check {ref.name} is larger than 64 KiB.")
        if hashlib.sha256(data).hexdigest() != ref.hash:
            return _note("The check changed after this occurrence was claimed.")
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            return _note(f"The check {ref.name} is not UTF-8 text.")

    async def _run_in_new_folder(self, argv: tuple[str, ...]) -> ExecResult | Failure:
        folder = self._scratch_root / self._ids.new_id()
        try:
            folder.mkdir(mode=stat.S_IRWXU, parents=True)
        except OSError as error:
            return _unmade(error)
        try:
            for inner in ("home", "tmp"):
                (folder / inner).mkdir(mode=stat.S_IRWXU)
        except OSError as error:
            _remove(folder)
            return _unmade(error)
        executor, env = self._wall(self._work, str(folder))
        command = Command(
            argv=argv,
            cwd=self._work,
            env=env,
            profile="check",
            wall_ms=CHECK_WALL_MS,
            capture_bytes=CAPTURE_BYTES,
        )
        try:
            ran = await executor.run(command)
        finally:
            _remove(folder)
        # The executor gives a result when it is cancelled, so the cancel of
        # this task is let through here, once the command has ended.
        task = asyncio.current_task()
        if task is not None and task.cancelling():
            raise asyncio.CancelledError
        return ran


def _answer(ran: ExecResult) -> tuple[CheckOutcome, tuple[Evidence, ...]]:
    output = _output(ran)
    if ran.overflowed:
        return "unknown", (_note("The check printed more than 1 MiB."),)
    if ran.exit_code in (0, 1):
        if output is None:
            return "unknown", (_note("The check gave no evidence."),)
        return ("pass" if ran.exit_code == 0 else "fail"), (output,)
    ended = _note(f"The check ended {_how(ran)}.")
    return "unknown", (ended,) if output is None else (ended, output)


def _how(ran: ExecResult) -> str:
    if ran.timed_out:
        return f"at its time limit of {CHECK_WALL_MS // 1000} seconds"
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


def _remove(folder: Path) -> None:
    """Remove a check's scratch folder, giving back the modes a check took off.

    A folder left behind is never read again, since each check gets a new
    one, so a removal that still fails is logged and the verdict stands.
    """
    try:
        shutil.rmtree(folder)
    except FileNotFoundError:
        return
    except OSError:
        try:
            _give_back_modes(folder)
            shutil.rmtree(folder)
        except OSError as error:
            _log.warning("A check's scratch folder was left: %s", error)


def _give_back_modes(folder: Path) -> None:
    """Give every folder in `folder` its owner's bits back, following no link.

    A check may take them off its own folders, and a folder without them
    cannot be emptied. Each folder is changed before the walk goes into it.
    """
    os.chmod(folder, stat.S_IRWXU)
    for _, names, _, handle in os.fwalk(folder):
        for name in names:
            found = os.stat(name, dir_fd=handle, follow_symlinks=False)
            if stat.S_ISDIR(found.st_mode):
                os.chmod(name, stat.S_IRWXU, dir_fd=handle)
