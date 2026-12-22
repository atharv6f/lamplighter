"""The key of the live tests, read from the Keychain as `chat` reads it."""

import pytest

from lamplighter.adapters import KeychainSecrets
from lamplighter.app.secrets import KEY_NAME, key_refusal
from lamplighter.ports import Failure, Secret


@pytest.fixture
def anthropic_key() -> Secret:
    found = KeychainSecrets().get(KEY_NAME)
    if isinstance(found, Failure):
        pytest.fail(key_refusal(found, KEY_NAME))
    return found
