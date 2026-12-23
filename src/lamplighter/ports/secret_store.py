"""The port for secrets kept outside the repo, and the value that holds one."""

import re
from typing import NoReturn, Protocol

from lamplighter.ports.failure import Failure
from lamplighter.ports.json_value import JsonObject

NAME_PATTERN = re.compile(r"[a-z][a-z0-9_]{0,63}")


# The `detail` of the failure of a secret that is not there.
MISSING: JsonObject = {"missing": True}


def is_missing(found: Failure) -> bool:
    """Say whether a `get` failed because the store has no secret of that name."""
    return found.detail == MISSING


class Secret:
    """A secret's value, which prints only as its name and cannot be saved.

    `repr`, `str` and `format` give `<secret NAME>`. Pickling and copying
    raise `TypeError`, and so does `json.dumps`, as for any object it does
    not know, so no writer of this repo can save one. Only `reveal` gives
    the value, and a test allows that call in two places.
    """

    __slots__ = ("_name", "_value")

    def __init__(self, name: str, value: str) -> None:
        """Hold `value` under `name`."""
        self._name = name
        self._value = value

    @property
    def name(self) -> str:
        """The secret's name, which is safe to show."""
        return self._name

    def reveal(self) -> str:
        """Give the value itself."""
        return self._value

    def __repr__(self) -> str:
        return f"<secret {self._name}>"

    def __str__(self) -> str:
        return repr(self)

    def __format__(self, spec: str) -> str:
        return repr(self)

    def __reduce_ex__(self, protocol: object) -> NoReturn:
        raise TypeError("a secret cannot be pickled")

    def __copy__(self) -> NoReturn:
        raise TypeError("a secret cannot be copied")

    def __deepcopy__(self, memo: object) -> NoReturn:
        raise TypeError("a secret cannot be copied")

    def __getstate__(self) -> NoReturn:
        raise TypeError("a secret cannot be saved")


class SecretStore(Protocol):
    """Keeps a secret by its name, in a store outside this repo.

    Callers can rely on this:

    - `get` only reads. It keeps no copy and writes nothing.
    - A missing secret, a locked store, a refusal to give it, no answer in
      time, and a value that is not text are each `needs_user`. Any other
      failure is `unavailable`. `is_missing` tells the first of them from
      the rest, so what a locked store holds is never taken for nothing.
    - `put` saves the value under the name, in place of any value there,
      and gives `None` only when a `get` read it back as written.
    - `remove` deletes the value under the name. A name with no value is
      not a failure, and a store that could not delete gives a failure,
      so `None` means the value is gone, from a locked store too.
    - No `Failure`, log line or exception holds any part of the value, or
      any output of the store's program.
    - A name matches `NAME_PATTERN`. Any other name is `invalid_input`.

    Each call blocks until the store answers, so a caller in the loop runs
    it in a worker thread.
    """

    def get(self, name: str) -> Secret | Failure:
        """Give the secret saved under `name`."""
        ...

    def put(self, name: str, value: Secret) -> None | Failure:
        """Save `value` under `name`, and read it back."""
        ...

    def remove(self, name: str) -> None | Failure:
        """Delete the value saved under `name`, if there is one."""
        ...
