"""What the capability `memory_test` works on, in the service and in the reader."""

import logging
from dataclasses import dataclass
from pathlib import Path

from lamplighter.app.code_place import CODE
from lamplighter.app.config import Config
from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.memory_probe import ProbeParts
from lamplighter.app.probe_set import ProbeSet, load_probe_set
from lamplighter.core import DailyCaps
from lamplighter.ports import ActStore, Failure

_log = logging.getLogger(__name__)

# The file of the last test's result, in the store's memory folder.
RESULT_FILE = "test_last.json"
# The folder in the store each test's throwaway stores are made in.
SCRATCH_FOLDER = "memory-test"
# The made-up probe set among our own files, whose results may keep words.
PROBE_SET = Path("bench") / "memory" / "probes.toml"


@dataclass(frozen=True)
class MemoryTester:
    """What a test runs with: the probe's parts, its set, its settings and the caps.

    `acts` saves what each of the test's runs spent in the service's own
    session, so the day's caps count it as they count a chat's runs.

    `probe_set` is the set of questions, read once as the service starts.
    `config` is the settings the service started with; the test reads
    none of your own folder, so its results hold nothing of yours.
    `scratch` is the folder the test's throwaway stores are made in, and
    removed with them.
    """

    probe: ProbeParts
    probe_set: ProbeSet
    config: Config
    caps: DailyCaps
    acts: ActStore
    scratch: Path


@dataclass(frozen=True)
class MemoryTestParts:
    """The file of the last result, and the tester, which only the service has."""

    result_file: Path
    tester: MemoryTester | None


def wire_memory_test(sources: WireSources) -> MemoryTestParts:
    """Build the memory test's parts: the reader reads the last result only.

    A probe set that cannot be read leaves the service with no tester, so
    `memory.test` is refused and the rest of the service runs: the file is
    one of our own, and a broken one is a fault to fix there, not a
    reason to stop.
    """
    memory = sources.folder / "memory"
    result_file = memory / RESULT_FILE
    running = sources.service
    if running is None or running.parts.memory_probe is None:
        return MemoryTestParts(result_file, None)
    probe_set = load_probe_set(CODE.files / PROBE_SET)
    if isinstance(probe_set, Failure):
        _log.warning("The memory test is off: %s", probe_set.message)
        return MemoryTestParts(result_file, None)
    tester = MemoryTester(
        probe=running.parts.memory_probe,
        probe_set=probe_set,
        config=sources.config,
        caps=running.caps,
        acts=running.opened.acts,
        scratch=sources.folder / SCRATCH_FOLDER,
    )
    return MemoryTestParts(result_file, tester)
