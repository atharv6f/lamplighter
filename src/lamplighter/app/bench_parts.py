"""What every part of the bench command is given, and the steps two parts share.

Each part is given its ports, the settings, the clock, the id source and
where to print, so a test runs it on the two fakes.
"""

import hashlib
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from lamplighter.app.bench_settings import BenchSettings, read_rule
from lamplighter.app.code_revision import UNKNOWN, code_revision
from lamplighter.app.config import Config, load_config, read_place
from lamplighter.app.config_record import config_from_record, record_of
from lamplighter.app.task_files import TaskSet, ignored_task_files, task_files
from lamplighter.app.task_set_view import TaskSetView, task_set_view
from lamplighter.bench import GateRule
from lamplighter.core import ScreenSettings
from lamplighter.ports import (
    BenchJobs,
    Clock,
    ConfigStore,
    ExperimentLedger,
    Failure,
    IdSource,
    LedgerRow,
    SecretStore,
    config_record_id,
)

# Harbor's own agents read the key from the environment; the harness's
# trials read it from the Keychain.
NO_KEY = "ANTHROPIC_API_KEY is not set."
AS_ROOT = (
    "The bench does not run as root: a command in a task's container would"
    " then be root too."
)
NOT_CAPPED = (
    "Claude Code keeps the key inside the container. Run it with the capped"
    " key of .env.bench."
)
NO_CHECKOUT = "The bench needs a git checkout, to record which code ran."
NOT_CLEAN = (
    "Commit your changes first: an experiment must name code that can be found again."
)
HELD_OUT = "The held-out tasks are run only by a planned experiment."
CHANGED_DURING = (
    "The checkout changed during the run set, so it is not written. Commit or"
    " undo the change, and run the command again."
)
DIRTY = "+dirty."

# Serves a `[screen]` on a port while a run set runs, and gives the run's
# exit code, or a Failure when the server would not start and the run set
# did not run.
type ServeScreen = Callable[
    [int, ScreenSettings, Callable[[], Awaitable[int]]], Awaitable[int | Failure]
]


@dataclass(frozen=True)
class BenchParts:
    """What the bench command is built from. A test gives its own.

    `root` is the checkout, which holds `bench/`. `check_jobs` keeps its
    job folders apart from the run sets', under `checks/` in the bench
    folder. `portable_id` gives the portable config id of loaded settings.
    `configs` gives the store of configs in a store's folder.
    `environ` is where Harbor's own agents' key and the mark of a capped
    key are read, and `secrets` where the harness's key is. `user` is the
    process's user id and group id, which a command in a task's container
    runs as. `screen_fault` gives why a side's screen could not be served
    on a port, and `serve_screen` serves it while its run set runs.
    `sweep` removes what readers of ended trials left, for a config with a
    browser, before a job of its trials starts, and says on the stream it
    is given what it could not remove.
    """

    jobs: BenchJobs
    check_jobs: BenchJobs
    ledger: ExperimentLedger
    clock: Clock
    ids: IdSource
    root: Path
    settings: BenchSettings
    harbor_version: str
    portable_id: Callable[[Config], str]
    configs: Callable[[str], ConfigStore]
    environ: Mapping[str, str]
    secrets: SecretStore
    user: tuple[int, int]
    screen_fault: Callable[[int, ScreenSettings], str | None]
    serve_screen: ServeScreen
    sweep: Callable[[Config, TextIO], Awaitable[None]]
    out: TextIO
    errors: TextIO

    def refuse(self, message: str) -> int:
        """Print why the command stops, and give its exit code."""
        print(message, file=self.errors)
        return 1

    def revision(self) -> str:
        """Give the code revision of the checkout as it is now."""
        return code_revision(self.root)

    def rule(self) -> GateRule | Failure:
        """Read the gate's rule from the checkout."""
        return read_rule(self.root / "bench" / "gate_rule.toml")

    def run_sets(self) -> Path:
        """Give the folder that holds a folder per run set, with its settings copy."""
        return Path(self.settings.dir) / "run_sets"


@dataclass(frozen=True, slots=True)
class LoadedSettings:
    """The config of one side, loaded, with its portable id and the SHA-256 of its file.

    For a settings file, `record` is None and the file is `path`. For a
    stored config, `record` is the config's file and the hash is of it,
    while `path` is the settings file that says where it runs.
    """

    path: Path
    config: Config
    portable_id: str
    sha256: str
    record: Path | None

    def file(self) -> Path:
        """Give the file a plan names for this side: the stored config, or settings."""
        return self.path if self.record is None else self.record


def task_view(root: Path, task_set: TaskSet) -> TaskSetView | Failure:
    """Read one task set's files in the checkout and give what they hold, faults too."""
    files = task_files(root, task_set)
    if isinstance(files, Failure):
        return files
    ignored = ignored_task_files(root, task_set)
    if isinstance(ignored, Failure):
        return ignored
    return task_set_view(files, ignored, task_set)


def loaded(parts: BenchParts, path: Path) -> LoadedSettings | str:
    """Load a settings file of the harness, or give the loader's line with the path."""
    try:
        data = path.read_bytes()
        config = load_config(path)
    except (OSError, ValueError) as error:
        return f"{path}: {error}"
    digest = hashlib.sha256(data).hexdigest()
    return LoadedSettings(path, config, parts.portable_id(config), digest, None)


def loaded_stored(settings: Path, record_file: Path) -> LoadedSettings | str:
    """Load a stored config to run where a settings file says, or give why not.

    Only the place is read from the settings file. The portable id is the
    record's own id, so it is the id the config was stored under when the
    file is whole.
    """
    try:
        place = read_place(settings)
    except (OSError, ValueError) as error:
        return f"{settings}: {error}"
    try:
        data = record_file.read_bytes()
        record = record_of(data)
        config = config_from_record(record, place)
    except (OSError, ValueError) as error:
        return f"{record_file}: {error}"
    digest = hashlib.sha256(data).hexdigest()
    return LoadedSettings(
        settings, config, config_record_id(record), digest, record_file
    )


def revision_fault(revision: str, clean: bool) -> str | None:
    """Give why a code revision cannot be used, or None.

    `unknown` never can. With `clean`, a changed checkout cannot either.
    """
    if revision == UNKNOWN:
        return NO_CHECKOUT
    if clean and DIRTY in revision:
        return NOT_CLEAN
    return None


async def ledger_rows(parts: BenchParts) -> list[LedgerRow] | Failure:
    """Give every row of the ledger."""
    rows = await parts.ledger.rows()
    return rows if isinstance(rows, Failure) else list(rows)
