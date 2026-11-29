"""What every test shares: no real own folder, and logging and the excepthook put back.

A command run through `main` puts the scrubbing handler on the root logger
and replaces `sys.excepthook`, once per process as a real start does. A
test process runs many, so each test gets back what it started with.
"""

import logging
import sys
from collections.abc import Iterator

import pytest

from lamplighter.app import config
from tests.own_folder_guard import guarded_own_context


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--part",
        default="0/1",
        help="Run only the crash table's cells whose place is i modulo n, as i/n.",
    )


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
