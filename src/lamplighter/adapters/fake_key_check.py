"""A provider that takes the keys a test says it takes. A KeyCheck for tests."""

from collections.abc import Collection

from lamplighter.ports import Failure, Secret


class FakeKeyCheck:
    """Takes the keys in `good` and refuses any other. Satisfies KeyCheck.

    `away` makes it answer nothing, as a provider that cannot be reached.
    """

    def __init__(self, good: Collection[str]) -> None:
        """Take the keys in `good`."""
        self._good = frozenset(good)
        self.away = False

    async def check(self, key: Secret) -> Failure | None:
        """Say whether the key is one of the good ones."""
        if self.away:
            return Failure(
                kind="unavailable",
                effect="none",
                message="The made-up provider could not be reached.",
                source="KeyCheck/fake",
            )
        if key.reveal() in self._good:
            return None
        return Failure(
            kind="needs_user",
            effect="none",
            message="The made-up provider did not accept this key.",
            source="KeyCheck/fake",
        )
