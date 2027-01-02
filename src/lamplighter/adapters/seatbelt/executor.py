"""The wall on macOS: every command runs under sandbox-exec, after a self-test."""

import asyncio
import hashlib
import os
import platform
import stat
import sys
from collections.abc import Sequence
from pathlib import Path

from lamplighter.adapters.command_run import kill_every_command, run_command
from lamplighter.adapters.seatbelt.coding_wall import (
    CodingWall,
    coding_rules,
    marker_twin,
)
from lamplighter.adapters.seatbelt.locked_files import lock_files
from lamplighter.adapters.seatbelt.profile import (
    CLOSED_TO_READS,
    GIT_SHUT_RULE,
    PROFILES,
    closed_rules,
    coding_profile_text,
    held_rules,
    profile_text,
    profiles_sha256,
    protected_param,
    texts_sha256,
)
from lamplighter.adapters.seatbelt.python_folder import python_folder
from lamplighter.ports import (
    Clock,
    Command,
    ExecResult,
    Failure,
    FrozenPath,
    JsonObject,
    Profile,
    closes_more,
    no_closed_paths,
    refused_command,
)

SANDBOX_EXEC = "/usr/bin/sandbox-exec"
_SOURCE = "Executor/seatbelt"
SELF_TEST_MS = 5_000
_TEST_CAPTURE = 65_536
_DETAIL_BYTES = 500


class SeatbeltExecutor:
    """Runs each command under Apple's sandbox. Satisfies Executor.

    The folders are resolved once, because a profile names real paths and
    on macOS `/tmp` and `/var` are links into `/private`. The first call
    runs the self-test, and its answer is kept for the life of the process:
    a wall that failed once is not trusted again. The protected paths are
    named in the wall's record, so a wall around other paths is another
    wall.

    A coding session's wall adds its rules, `coding`. Its profiles are
    written to files beside its marker, and read from there, since their
    frozen paths may pass the length of a command line. Each file is named
    by the hash of its text, so two walls that share a marker never share
    a file, and each command first checks that its file still holds that
    text. Each command also makes sure the marker's twin, an empty file,
    is there beside it, and that each locked file holds its flag.
    """

    def __init__(
        self,
        work: str,
        scratch: str,
        state: str,
        protected: Sequence[str],
        clock: Clock,
        coding: CodingWall | None = None,
    ) -> None:
        """Wall commands into `work` and `scratch`, and away from the rest."""
        self._work = os.path.realpath(work)
        self._scratch = os.path.realpath(scratch)
        self._state = os.path.realpath(state)
        self._protected = tuple(os.path.realpath(path) for path in protected)
        self._clock = clock
        resolved = None if coding is None else self._resolved(coding, work, scratch)
        self._coding = resolved
        # Each profile's file and text, for a coding session's wall.
        self._files = None if resolved is None else self._coding_files(resolved)
        self._wall: JsonObject = {
            "adapter": "seatbelt",
            "profile_sha256": (
                profiles_sha256(len(self._protected))
                if self._files is None
                else texts_sha256([text for _, text in self._files.values()])
            ),
            "protected": list(self._protected),
            "os_version": platform.mac_ver()[0],
            "kernel": platform.version(),
        }
        self._testing = asyncio.Lock()
        self._tested = False
        self._test_failure: Failure | None = None

    async def run(self, command: Command) -> ExecResult | Failure:
        """Run the command behind the wall, or give why the wall is not up."""
        refused = refused_command(command, Path(self._work), _SOURCE)
        if refused is not None:
            return refused
        if closes_more(command) and self._files is not None:
            return no_closed_paths(_SOURCE)
        return await run_command(
            [*self._prefix(command.profile, self._added(command)), *command.argv],
            command.cwd,
            command.env,
            command.wall_ms,
            command.capture_bytes,
            self._clock,
            self._wall_is_up,
        )

    def wall(self) -> JsonObject:
        """Give the record that names this wall, the same for the process's life."""
        return dict(self._wall)

    def kill_all(self) -> None:
        """Kill every command still running, at once."""
        kill_every_command()

    def _added(self, command: Command) -> str:
        # The rules for this command alone, which go last.
        roots = (self._work, self._scratch)
        rules = (
            closed_rules(command.closed, roots),
            held_rules(command.held, roots),
            GIT_SHUT_RULE * command.git_shut,
        )
        return "\n".join(filter(None, rules))

    def _prefix(self, profile: Profile, added: str = "") -> list[str]:
        if self._files is None:
            text = profile_text(profile, len(self._protected))
            source = ["-p", f"{text}\n{added}" if added else text]
        else:
            source = ["-f", self._files[profile][0]]
        return [
            SANDBOX_EXEC,
            *source,
            f"-DWORK={self._work}",
            f"-DSCRATCH={self._scratch}",
            f"-DSTATE={self._state}",
            f"-DPYTHON={python_folder()}",
            *(
                f"-D{protected_param(place)}={path}"
                for place, path in enumerate(self._protected)
            ),
            "--",
        ]

    async def _wall_is_up(self) -> Failure | None:
        # The runner awaits this behind its shield, so no cancel reaches the
        # self-test. A killed self-test command would read as a failed wall.
        # The files are checked before every command, since a discard or
        # another process may have removed one since the last.
        written = self._coding_problem() or self._written()
        if written is not None:
            return written
        async with self._testing:
            if not self._tested:
                self._test_failure = await self._self_test()
                self._tested = True
        return self._test_failure or await self._locked()

    async def _locked(self) -> Failure | None:
        # Before every command, since the copy's checkout writes its files
        # in a wall that locks none, and a later wall must find them locked.
        # A look at up to `MOST_LOCKED` files goes off the event loop.
        if self._coding is None:
            return None
        paths = [rule.path for rule in self._coding.frozen if rule.how == "locked"]
        problem = await asyncio.to_thread(lock_files, paths)
        return None if problem is None else _unavailable(problem)

    def _coding_problem(self) -> Failure | None:
        if self._coding is None:
            return None
        # Another wall could read a marker the read rule leaves open, and
        # the harness would take that wall's processes for this one's.
        marker = self._coding.marker
        if not any(marker.startswith(f"{closed}/") for closed in CLOSED_TO_READS):
            return _unavailable(
                f"The wall's marker {marker} is not in a folder every wall is"
                " closed to, such as your home folder."
            )
        roots = (f"{self._work}/", f"{self._scratch}/")
        for rule in self._coding.frozen:
            if rule.how != "name" and not rule.path.startswith(roots):
                return _unavailable(
                    f"The frozen path {rule.path} is outside the copy's folders,"
                    " where no rule of the wall can keep it."
                )
        return None

    def _written(self) -> Failure | None:
        for path, text in ({} if self._files is None else self._files).values():
            problem = _write_profile(path, text)
            if problem is not None:
                return _unavailable(
                    f"The wall's profile could not be written to {path}: {problem}"
                )
        if self._coding is not None:
            # The sandbox's check denies any process a path where no file
            # is, so the twin must be there for the wall's processes to be
            # found by it.
            twin = marker_twin(self._coding.marker)
            problem = _write_profile(twin, "")
            if problem is not None:
                return _unavailable(
                    f"The wall's twin {twin} could not be made: {problem}"
                )
        return None

    def _coding_files(self, coding: CodingWall) -> dict[Profile, tuple[str, str]]:
        added = coding_rules(coding, (self._work, self._scratch))
        texts: dict[Profile, str] = {
            profile: coding_profile_text(profile, len(self._protected), added)
            for profile in PROFILES
        }
        return {
            profile: (f"{coding.marker}.{_text_sha256(text)[:16]}.sb", text)
            for profile, text in texts.items()
        }

    def _resolved(self, coding: CodingWall, work: str, scratch: str) -> CodingWall:
        # The rules name real paths, as the folders are named. Only the
        # folders' part is resolved: a frozen path may itself be a link,
        # and the rule must name the link, not where it leads.
        given = ((work, self._work), (scratch, self._scratch))

        def real(path: str) -> str:
            for before, after in given:
                if path == before or path.startswith(before.rstrip("/") + "/"):
                    return after + path[len(before.rstrip("/")) :]
            return path

        frozen = tuple(
            rule if rule.how == "name" else FrozenPath(rule.how, real(rule.path))
            for rule in coding.frozen
        )
        return CodingWall(frozen, coding.loopback, os.path.realpath(coding.marker))

    async def _self_test(self) -> Failure | None:
        if sys.platform != "darwin":
            return _unavailable(f"The wall needs macOS, and this is {sys.platform}.")
        if not os.path.isfile(SANDBOX_EXEC):
            return _unavailable(f"The wall needs {SANDBOX_EXEC}, and it is not there.")
        name = f".lamplighter-wall-test-{os.getpid()}"
        allowed = Path(self._scratch, "tmp", name)
        denied = Path(self._state, name)
        # A command may write in the scratch folder, so it may have left
        # something at the test's name.
        if not _cleared(allowed):
            return _unavailable(
                f"The wall's self-test could not run: {allowed} is in the way."
                " Remove it, then start again."
            )
        wrote = await self._test_run("/usr/bin/touch", str(allowed))
        if isinstance(wrote, Failure):
            return wrote
        made = allowed.is_file()
        _cleared(allowed)
        if wrote.exit_code != 0 or not made:
            return _failed_test(f"a write to {allowed.parent} was refused", wrote)
        into_state = await self._test_run("/usr/bin/touch", str(denied))
        if isinstance(into_state, Failure):
            return into_state
        leaked = denied.exists()
        denied.unlink(missing_ok=True)
        # A command that did not end refused nothing.
        if into_state.exit_code in (0, None) or leaked:
            return _failed_test(f"a write to {self._state} was not refused", into_state)
        listed = await self._test_run("/bin/ls", self._state)
        if isinstance(listed, Failure):
            return listed
        if listed.exit_code in (0, None):
            return _failed_test(f"a listing of {self._state} was not refused", listed)
        return None

    async def _test_run(self, *argv: str) -> ExecResult | Failure:
        ran = await run_command(
            [*self._prefix("workspace_write"), *argv],
            self._work,
            {},
            SELF_TEST_MS,
            _TEST_CAPTURE,
            self._clock,
            _tested_already,
        )
        if isinstance(ran, Failure):
            return _unavailable(f"The wall could not be started: {ran.message}")
        return ran


def _write_profile(path: str, text: str) -> str | None:
    # A new file and a rename, so a command never reads half a profile. The
    # part is named for this process, since another may write the same file.
    try:
        if _holds(path, text):
            return None
        part = f"{path}.{os.getpid()}.part"
        Path(part).write_text(text, encoding="utf-8")
        os.replace(part, path)
    except OSError as error:
        return error.strerror or str(error)
    return None


def _holds(path: str, text: str) -> bool:
    try:
        return Path(path).read_text(encoding="utf-8") == text
    except (FileNotFoundError, UnicodeDecodeError):
        return False


def _text_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _cleared(path: Path) -> bool:
    """Remove a file, a link or an empty folder at `path`, and say if none is left."""
    try:
        found = path.lstat()
    except FileNotFoundError:
        return True
    try:
        if stat.S_ISDIR(found.st_mode):
            path.rmdir()
        else:
            path.unlink()
    except OSError:
        return False
    return True


async def _tested_already() -> Failure | None:
    return None


def _failed_test(what: str, result: ExecResult) -> Failure:
    # What sandbox-exec printed goes to the log, not into the message.
    return Failure(
        kind="unavailable",
        effect="none",
        message=(
            f"The wall's self-test failed: {what}. No command runs until the"
            " harness starts again."
        ),
        source=_SOURCE,
        detail={
            "exit_code": result.exit_code,
            "signal": result.signal,
            "output": result.output[:_DETAIL_BYTES].decode("utf-8", "replace"),
        },
    )


def _unavailable(message: str) -> Failure:
    return Failure(kind="unavailable", effect="none", message=message, source=_SOURCE)
