"""A scrub with no secret, for stores a test builds, and a made-up key."""

from lamplighter.adapters import FakeSecrets
from lamplighter.adapters.redacting import Redaction
from lamplighter.ports import Secret

MADE_UP_KEY = "made-up-key-0000"


def _no_hit(store: str, name: str) -> None:
    raise AssertionError(f"a secret {name} reached the {store}")


# No secret is in use, so nothing is ever found.
NO_SECRETS = Redaction((), _no_hit)


def made_up_key() -> Secret:
    return Secret("anthropic", MADE_UP_KEY)


def keychain_with_key() -> FakeSecrets:
    """A store in place of the Keychain, holding the made-up key."""
    return FakeSecrets({"anthropic": MADE_UP_KEY})
