"""What the service's log says of a secret it starts without."""

import logging

import pytest

from lamplighter.adapters import FakeSecrets
from lamplighter.app.main import read_if_set
from lamplighter.ports import Failure, Secret


class _Locked(FakeSecrets):
    def get(self, name: str) -> Secret | Failure:
        return Failure("needs_user", "none", f"No {name} for you.", "made_up")


def test_a_secret_that_is_not_set_is_no_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)

    assert read_if_set(FakeSecrets({}), "made_up_key") is None

    (said,) = caplog.records
    assert said.levelno == logging.INFO
    assert said.getMessage() == "The Keychain item made_up_key is not set."


def test_a_secret_that_cannot_be_read_is_a_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    assert read_if_set(_Locked({}), "made_up_key") is None

    (said,) = caplog.records
    assert said.levelno == logging.WARNING
    assert "could not be read" in said.getMessage()
