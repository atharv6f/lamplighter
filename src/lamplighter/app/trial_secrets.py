"""The trial instance's secrets: your key, beside its own bot token and ping URL."""

from lamplighter.app.config import Instance
from lamplighter.app.secrets import KEY_NAME
from lamplighter.ports import Failure, Secret, SecretStore


class TrialSecrets:
    """Gives the key from `yours`, and the rest from `own`. Satisfies SecretStore.

    The key stays one Keychain item, under your instance's service, so it
    is changed in one place. The trial's bot and ping are its own, so it
    never answers on your bot or pings your check.
    """

    def __init__(self, yours: SecretStore, own: SecretStore) -> None:
        """Read the key from `yours`, and the rest from `own`."""
        self._yours, self._own = yours, own

    def get(self, name: str) -> Secret | Failure:
        """Give the secret saved under `name`, from the store that keeps it."""
        return (self._yours if name == KEY_NAME else self._own).get(name)


def keychain_service(instance: Instance) -> str:
    """Give the Keychain service an instance's bot token and ping URL are under."""
    return "lamplighter" if instance == "main" else f"lamplighter-{instance}"
