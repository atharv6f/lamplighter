"""What every test shares: no real own folder, and logging and the excepthook put back.

A command run through `main` puts the scrubbing handler on the root logger
and replaces `sys.excepthook`, once per process as a real start does. A
test process runs many, so each test gets back what it started with.
"""

import logging
import os
import shutil
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

from lamplighter.app import config
from tests.own_folder_guard import guarded_own_context


@pytest.fixture(autouse=True)
def _no_real_own_folder(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "own_context", guarded_own_context)


@pytest.fixture(autouse=True)
def _logging_put_back() -> Iterator[None]:
    root = logging.getLogger()
    handlers = list(root.handlers)
    hook = sys.excepthook
    yield
    root.handlers[:] = handlers
    sys.excepthook = hook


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
