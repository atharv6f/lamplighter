"""What every test shares: no real own folder or screen, settings put back, kits closed.

A command run through `main` puts the scrubbing handler on the root logger,
replaces `sys.excepthook` and sets the umask, once per process as a real
start does, and the service's log sets levels too. A test process runs
many, so each test gets back what it started with.
"""

import logging
import os
import shutil
import sys
import tempfile
import zlib
from collections.abc import Iterator
from pathlib import Path

import pytest

from lamplighter.app import config, main
from tests.closed_at_end import close_all
from tests.own_folder_guard import guarded_own_context


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--part",
        default="0/1",
        help="Run only the crash table's cells whose place is i modulo n, as i/n.",
    )
    parser.addoption(
        "--seeds",
        default="0:10",
        help="Play the drawn stretches of seeds start to end - 1, as start:end.",
    )
    parser.addoption(
        "--seed",
        type=int,
        default=None,
        help="Play the drawn stretch of this one seed, in place of --seeds.",
    )
    parser.addoption(
        "--plan",
        default=None,
        help="Play this saved stretch and plan, not those in tests/sim/found.",
    )
    parser.addoption(
        "--split",
        default="0/1",
        help="Run only the tests whose id's checksum is i modulo n, as i/n.",
    )


def in_split(split: str, test_id: str) -> bool:
    """Say whether the test is in the part `i/n` of a run split over n machines.

    By the checksum of its id alone, so a test is in exactly one part on
    every machine, whatever else that machine collects and in what order.
    """
    place, _, count = split.partition("/")
    if not (place.isdecimal() and count.isdecimal() and int(place) < int(count)):
        raise pytest.UsageError(f"--split {split} names no part: i must be 0 to n - 1")
    return zlib.crc32(test_id.encode()) % int(count) == int(place)


# Last, so the parts are of the tests the marks chose, and each test of
# another part is counted as left out.
@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    split = str(config.getoption("--split"))
    others = [item for item in items if not in_split(split, item.nodeid)]
    if others:
        config.hook.pytest_deselected(items=others)
        items[:] = [item for item in items if in_split(split, item.nodeid)]


@pytest.fixture(autouse=True)
def _no_real_own_folder(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "own_context", guarded_own_context)


@pytest.fixture(autouse=True)
def screen_home(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> Path:
    """The screen's folder a command run through `main` uses: a made-up one.

    A `store delete` or screen command sweeps the screen's datasets, so a
    test that runs one must never reach the real screen of the Mac it runs
    on. A test asks for this fixture to put a made-up screen there.
    """
    folder = tmp_path_factory.mktemp("home") / "lamplighter-models" / "screen"
    monkeypatch.setattr(main, "SCREEN_HOME", str(folder))
    return folder


@pytest.fixture(autouse=True)
def _umask_put_back() -> Iterator[None]:
    # A test that makes files and folders reads their modes, which the
    # umask a start sets before it would change.
    was = os.umask(0o022)
    os.umask(was)
    yield
    os.umask(was)


# The loggers the service's log sets to warnings.
_QUIETED = ("httpx", "httpcore")


@pytest.fixture(autouse=True)
def _logging_put_back() -> Iterator[None]:
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    quiet = {name: logging.getLogger(name).level for name in _QUIETED}
    hook = sys.excepthook
    raising = logging.raiseExceptions
    yield
    logging.raiseExceptions = raising
    for added in root.handlers:
        if added not in handlers:
            # The service's log file is closed, not left open.
            added.close()
    root.handlers[:] = handlers
    root.setLevel(level)
    for name, was in quiet.items():
        logging.getLogger(name).setLevel(was)
    sys.excepthook = hook


@pytest.fixture(autouse=True)
def _kits_closed() -> Iterator[None]:
    yield
    close_all()


@pytest.fixture
def short_tmp() -> Iterator[Path]:
    """Give a new folder with a short path, for a store with a socket in it.

    A socket's path is at most 103 bytes on macOS, where the temporary
    folder is long, so the folder is made in /tmp and removed after. Its
    path is resolved, since /tmp is a link there and the tool folders take
    no link.
    """
    folder = Path(os.path.realpath(tempfile.mkdtemp(prefix="ll", dir="/tmp")))
    yield folder
    shutil.rmtree(folder)
