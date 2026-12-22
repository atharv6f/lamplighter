"""The port for asking a provider whether it takes a key."""

from typing import Protocol

from lamplighter.ports.failure import Failure
from lamplighter.ports.secret_store import Secret


class KeyCheck(Protocol):
    """One provider, asked whether it takes a key.

    Callers can rely on this:

    - `check` answers within ten seconds. It costs nothing and changes
      nothing at the provider.
    - None means the provider takes the key.
    - A Failure of kind `needs_user` means it refused the key itself.
    - A Failure of kind `unavailable` means it is not known: the provider
      could not be reached, or it answered in some other way.
    - No Failure holds any part of the key, and none is raised.
    """

    async def check(self, key: Secret) -> Failure | None:
        """Say whether the provider takes the key."""
        ...
