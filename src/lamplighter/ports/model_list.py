"""The port for asking an account which models it may use."""

from dataclasses import dataclass
from typing import Protocol

from lamplighter.ports.failure import Failure
from lamplighter.ports.secret_store import Secret


@dataclass(frozen=True, slots=True)
class OfferedModel:
    """One model an account offers. `id` is what a request calls it.

    `window` is the most tokens a prompt and its reply may have together, or
    None where the account does not say. `label` is the name a person knows
    it by, or None where the account gives only the id. `images` says whether
    it sees images, or is None where the account does not say.
    """

    id: str
    window: int | None
    label: str | None = None
    images: bool | None = None


class ModelList(Protocol):
    """One account, asked which models it may use.

    Callers can rely on this:

    - `offered` answers within ten seconds. It costs nothing and changes
      nothing at the account.
    - The models come in the account's own order, each id once.
    - A Failure of kind `needs_user` means it refused the key.
    - A Failure of kind `unavailable` means the list is not known: the
      account could not be reached, or gave no list that can be read.
    - No Failure holds any part of the key, and none is raised.
    """

    async def offered(self, key: Secret) -> tuple[OfferedModel, ...] | Failure:
        """Give the models the account may use."""
        ...
