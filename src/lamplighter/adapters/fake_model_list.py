"""An account that offers the models a test says. A ModelList for tests."""

from collections.abc import Sequence

from lamplighter.ports import Failure, OfferedModel, Secret


class FakeModelList:
    """Offers `models` to the key `good` and refuses any other. Satisfies ModelList.

    `away` makes it answer nothing, as an account that cannot be reached.
    """

    def __init__(self, good: str, models: Sequence[OfferedModel]) -> None:
        """Take the good key and the models."""
        self._good = good
        self._models = tuple(models)
        self.away = False

    async def offered(self, key: Secret) -> tuple[OfferedModel, ...] | Failure:
        """Give the models, when the key is the good one."""
        if self.away:
            return Failure(
                kind="unavailable",
                effect="none",
                message="The made-up account could not be reached.",
                source="ModelAccount/fake",
            )
        if key.reveal() == self._good:
            return self._models
        return Failure(
            kind="needs_user",
            effect="none",
            message="The made-up account did not accept this key.",
            source="ModelAccount/fake",
        )
