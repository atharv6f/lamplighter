"""What every test shares: no test reads the real own folder of whoever runs it."""

import pytest

from lamplighter.app import config
from tests.own_folder_guard import guarded_own_context


@pytest.fixture(autouse=True)
def _no_real_own_folder(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "own_context", guarded_own_context)
