"""Secrets a test gives, held in memory. A SecretStore for tests."""

from collections.abc import Mapping

from lamplighter.ports import MISSING, NAME_PATTERN, Failure, Secret

_SOURCE = "SecretStore/fake"


class FakeSecrets:
    """Keeps a secret for each name it was given or saved. Satisfies SecretStore.

    A test reads `saved` to see what was saved. A saved secret is held as
    it was given, so the fake never reveals one.
    """

    def __init__(self, values: Mapping[str, str]) -> None:
        """Hold `values`, by name."""
        self.saved = {name: Secret(name, value) for name, value in values.items()}

    def get(self, name: str) -> Secret | Failure:
        """Give the secret for `name`, or `needs_user` when there is none."""
        if not NAME_PATTERN.fullmatch(name):
            return _not_a_name(name)
        found = self.saved.get(name)
        if found is None:
            return Failure(
                kind="needs_user",
                effect="none",
                message=f"There is no secret named {name}.",
                source=_SOURCE,
                detail=MISSING,
            )
        return found

    def put(self, name: str, value: Secret) -> None | Failure:
        """Save `value` under `name`, in place of any value there."""
        if not NAME_PATTERN.fullmatch(name):
            return _not_a_name(name)
        self.saved[name] = value
        return None

    def remove(self, name: str) -> None | Failure:
        """Delete the value under `name`, if there is one."""
        if not NAME_PATTERN.fullmatch(name):
            return _not_a_name(name)
        self.saved.pop(name, None)
        return None


def _not_a_name(name: str) -> Failure:
    return Failure(
        kind="invalid_input",
        effect="none",
        message=f"{name!r} is not a secret's name.",
        source=_SOURCE,
    )
