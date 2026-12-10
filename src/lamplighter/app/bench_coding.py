"""Sets up a bench trial of a coding task: its test rules, its run_tests and its spec.

A coding task's task.toml names its visible tests' command and its
protected paths. Its trial runs as a coding session does on its copy,
with the trial's container as the copy: the run reads the coding text,
and is offered a `run_tests` that judges the work folder against the
folder as the trial began.
"""

import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from lamplighter.adapters.builtin_tools import command_env
from lamplighter.adapters.coding_tools import (
    ListedFile,
    TrialTests,
    TrialWalls,
    list_folder,
)
from lamplighter.app.code_settings import RUNNER_FILES, modules_run_by
from lamplighter.app.config import Config
from lamplighter.app.joined_tools import JoinedTools
from lamplighter.bench import ReviewSession, TaskSession, task_session
from lamplighter.core import RunSpec, trial_coding_spec
from lamplighter.ports import (
    Clock,
    Failure,
    IdSource,
    TestRules,
    ToolProvider,
    name_key,
    protected_paths,
)

# A trial's tests get this long; the run's own limit is behind it.
TEST_SECONDS = 300
# The caps of a change, as `[code]`'s defaults set them.
MOST_LINES = 1000
MOST_FILES = 50


@dataclass(frozen=True)
class CodingTrial:
    """A coding trial's spec and tools: the chat's, with its coding text and tests."""

    spec: RunSpec
    tools: ToolProvider


def task_session_of(task_folder: Path) -> TaskSession | ReviewSession | None | str:
    """Give the session the task's task.toml names, None for none, or why it cannot.

    A task.toml that cannot be read is the bench's own fault, as the
    task's other files are.
    """
    try:
        parsed = tomllib.loads((task_folder / "task.toml").read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        return f"The task's task.toml cannot be read: {error}"
    metadata = parsed.get("metadata", {})
    if not isinstance(metadata, dict):
        return "The task's task.toml has no [metadata] table."
    return task_session(metadata)  # pyright: ignore[reportUnknownArgumentType]


def trial_rules(task: str, session: TaskSession) -> TestRules:
    """Give how a coding task's tests are run, named by the task's folder."""
    return TestRules(
        repo=task,
        command=session.test_command,
        seconds=TEST_SECONDS,
        protected=session.protected,
        runner_files=RUNNER_FILES,
        modules=modules_run_by(session.test_command),
        env="none",
        loopback=False,
        record=(),
        max_lines=MOST_LINES,
        max_files=MOST_FILES,
    )


async def coding_trial(
    spec: RunSpec,
    tools: ToolProvider,
    walls: TrialWalls,
    python: str,
    config: Config,
    rules: TestRules,
    clock: Clock,
    ids: IdSource,
) -> CodingTrial | Failure:
    """List the work folder as the trial begins, and give the run's spec and tools.

    `python` is the container's own Python, which lists and copies the
    folder for `run_tests`.
    """
    work, env = config.tools.work_dir, command_env(config.tools)
    base = await list_folder(walls.agent, python, work, work, env)
    if isinstance(base, Failure):
        return base
    tests = TrialTests(
        walls,
        python,
        work,
        base,
        rules,
        env,
        clock,
        ids,
        config.tools.output_cap_chars,
    )
    return CodingTrial(
        trial_coding_spec(spec, rules, open_folders(base, rules)),
        JoinedTools(tools, tests),
    )


def open_folders(base: Sequence[ListedFile], rules: TestRules) -> tuple[str, ...]:
    """Give the protected paths that are folders of the base, where new files may go.

    The tests check lets a change add a file only inside a protected folder
    the base has, so only those are named as open. Names are compared as
    the Mac's disk compares them, with case folded.
    """
    folders: set[str] = set()
    for item in base:
        parts = item.path.split("/")
        folders.update(name_key("/".join(parts[:end])) for end in range(1, len(parts)))
    return tuple(
        path for path in protected_paths(rules) if name_key(path.rstrip("/")) in folders
    )
