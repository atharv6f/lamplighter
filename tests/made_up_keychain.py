"""A made-up Keychain of lamplighter items, and a made-up `security -i` for it."""

import re

from lamplighter.ports import NAME_PATTERN, Failure, Secret

# The Keychain adapter's own rules for a value: one line of printable
# ASCII, at most 4,096 characters, and not all hex.
ONE_LINE = re.compile(r"[\x21-\x7e]{1,4096}")
HEX = re.compile(r"(?:[0-9a-f]{2})+")


class MadeUpKeychain:
    """The lamplighter items of a made-up Keychain, and a made-up `security -i`.

    `refuse` names accounts whose add does nothing, as a Keychain that
    did not take one would. `code` is the exit code `security` gives. A
    `locked` Keychain reads, writes and deletes nothing, and says so.
    """

    def __init__(self, refuse: frozenset[str] = frozenset(), code: int = 0) -> None:
        self.items: dict[str, str] = {}
        self.refuse = refuse
        self.code = code
        self.runs: list[str] = []
        self.asked: list[str] = []
        self.locked = False

    def get(self, name: str) -> Secret | Failure:
        assert NAME_PATTERN.fullmatch(name), name
        self.asked.append(name)
        value = self.items.get(name)
        if self.locked:
            return Failure("needs_user", "none", "The Keychain is locked.", "made-up")
        if value is None:
            return Failure("needs_user", "none", "There is no item.", "made-up")
        if not ONE_LINE.fullmatch(value) or HEX.fullmatch(value):
            return Failure("unavailable", "none", "Not one line of text.", "made-up")
        return Secret(name, value)

    def put(self, name: str, value: Secret) -> None | Failure:
        assert NAME_PATTERN.fullmatch(name), name
        if self.locked:
            return Failure("needs_user", "none", "The Keychain is locked.", "made-up")
        if name not in self.refuse:
            self.items[name] = value.reveal()
        if self.items.get(name) != value.reveal():
            return Failure("unavailable", "unknown", "Did not read back.", "made-up")
        return None

    def remove(self, name: str) -> None | Failure:
        assert NAME_PATTERN.fullmatch(name), name
        if self.locked:
            return Failure("needs_user", "none", "The Keychain is locked.", "made-up")
        self.items.pop(name, None)
        return None

    def run(self, commands: str) -> int | None:
        self.runs.append(commands)
        if self.locked:
            return 36
        for line in commands.splitlines():
            words = line.split(" ")
            account = words[words.index("-a") + 1]
            if words[0] == "add-generic-password" and account not in self.refuse:
                self.items[account] = words[words.index("-w") + 1]
            elif words[0] == "delete-generic-password":
                self.items.pop(account, None)
        return self.code

    def find(self, account: str) -> int | None:
        # The exit codes of `security find-generic-password`: 36 locked,
        # 44 no such item.
        if self.locked:
            return 36
        return 0 if account in self.items else 44
