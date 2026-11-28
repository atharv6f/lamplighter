"""Secrets a test gives, held in memory. A SecretStore for tests."""

from collections.abc import Mapping

from lamplighter.ports import NAME_PATTERN, Failure, Secret

_SOURCE = "SecretStore/fake"


class FakeSecrets:
    """Gives a secret for each name it was given. Satisfies SecretStore."""

    def __init__(self, values: Mapping[str, str]) -> None:
        """Hold `values`, by name."""
        self._values = dict(values)

    def get(self, name: str) -> Secret | Failure:
        """Give the secret for `name`, or `needs_user` when there is none."""
        if not NAME_PATTERN.fullmatch(name):
            return Failure(
                kind="invalid_input",
                effect="none",
                message=f"{name!r} is not a secret's name.",
                source=_SOURCE,
            )
        value = self._values.get(name)
        if value is None:
            return Failure(
                kind="needs_user",
                effect="none",
                message=f"There is no secret named {name}.",
                source=_SOURCE,
            )
        return Secret(name, value)
