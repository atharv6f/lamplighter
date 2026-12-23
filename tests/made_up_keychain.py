"""A made-up Keychain of lamplighter items, kept as the Keychain adapter keeps them."""

import re

from lamplighter.ports import MISSING, NAME_PATTERN, Failure, Secret

# The Keychain adapter's own rules for a value: one line of printable
# ASCII, at most 4,096 characters, and not all hex.
ONE_LINE = re.compile(r"[\x21-\x7e]{1,4096}")
HEX = re.compile(r"(?:[0-9a-f]{2})+")
# It gives the value to a program that reads quotes and a backslash as its own.
QUOTED = re.compile(r"[\"'\\]")


class MadeUpKeychain:
    """The lamplighter items of a made-up Keychain. Satisfies SecretStore.

    `refuse` names items whose write does not read back and whose delete
    fails, as a Keychain that did not take a change would. A `locked`
    Keychain reads, writes and deletes nothing, and says so. `asked` lists
    each name read, and `changed` each name written or deleted, in order.
    """

    def __init__(self, refuse: frozenset[str] = frozenset()) -> None:
        self.items: dict[str, str] = {}
        self.refuse = refuse
        self.asked: list[str] = []
        self.changed: list[str] = []
        self.locked = False

    def get(self, name: str) -> Secret | Failure:
        assert NAME_PATTERN.fullmatch(name), name
        self.asked.append(name)
        value = self.items.get(name)
        if self.locked:
            return _locked()
        if value is None:
            return Failure(
                "needs_user", "none", "There is no item.", "made-up", detail=MISSING
            )
        if not ONE_LINE.fullmatch(value) or HEX.fullmatch(value):
            return Failure("unavailable", "none", "Not one line of text.", "made-up")
        return Secret(name, value)

    def put(self, name: str, value: Secret) -> None | Failure:
        assert NAME_PATTERN.fullmatch(name), name
        if self.locked:
            return _locked()
        if QUOTED.search(value.reveal()):
            return Failure("invalid_input", "none", "Not one word.", "made-up")
        self.changed.append(name)
        if name in self.refuse:
            return Failure("unavailable", "unknown", "Did not read back.", "made-up")
        self.items[name] = value.reveal()
        return None

    def remove(self, name: str) -> None | Failure:
        assert NAME_PATTERN.fullmatch(name), name
        if self.locked:
            return _locked()
        self.changed.append(name)
        if name in self.refuse:
            return Failure("unavailable", "none", "Not deleted.", "made-up")
        self.items.pop(name, None)
        return None


def _locked() -> Failure:
    return Failure("needs_user", "none", "The Keychain is locked.", "made-up")
